"""Cloudflare Workers AI client locked to one free model. No paid fallback."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Callable

from . import MODEL_ID
from .budget import MAX_OUTPUT_TOKENS, estimate_neurons, estimate_tokens
from .prompt import SCHEMA
from .validate import parse_model_text

API_ROOT = "https://api.cloudflare.com/client/v4/accounts"
Transport = Callable[[str, dict, dict], tuple[int, dict]]


class ModelError(Exception):
    def __init__(self, message: str, *, code: int | None = None, http_status: int | None = None, retryable: bool = False, stop_day: bool = False, paid: bool = False, auth: bool = False):
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.retryable = retryable
        self.stop_day = stop_day
        self.paid = paid
        self.auth = auth


def credentials() -> tuple[str, str]:
    return os.environ.get("CF_ACCOUNT_ID", "").strip(), os.environ.get("CF_API_TOKEN", "").strip()


def free_enabled() -> bool:
    return os.environ.get("CEPE_AI_FREE_ENABLED", "").strip().lower() == "true"


def mock_enabled() -> bool:
    return os.environ.get("CEPE_AI_MOCK", "").strip() in {"1", "true", "TRUE"}


def endpoint(account_id: str) -> str:
    return f"{API_ROOT}/{account_id}/ai/run/{MODEL_ID}"


def default_transport(url: str, headers: dict, payload: dict) -> tuple[int, dict]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = {"success": False, "errors": [{"message": raw[:300]}]}
        return exc.code, body
    except TimeoutError as exc:
        raise ModelError("模型请求超时", retryable=True) from exc
    except urllib.error.URLError as exc:
        raise ModelError(f"模型请求失败: {exc.reason}", retryable=True) from exc


def _error_codes(body: dict) -> list[int]:
    codes = []
    for item in body.get("errors") or []:
        if not isinstance(item, dict):
            continue
        try:
            codes.append(int(item.get("code")))
        except (TypeError, ValueError):
            continue
    return codes


def classify_error(status: int, body: dict) -> ModelError:
    codes = _error_codes(body)
    message = "; ".join(str((e.get("message") if isinstance(e, dict) else e) or e) for e in (body.get("errors") or [])) or f"HTTP {status}"
    if status in {401, 403} and 5035 not in codes:
        if 5035 in codes or "paid" in message.lower():
            return ModelError("模型要求付费计划，已停止云端调用", code=5035, http_status=status, paid=True)
        return ModelError("Cloudflare 鉴权失败", code=codes[0] if codes else None, http_status=status, auth=True)
    if 5035 in codes or (status == 403 and 5035 in codes):
        return ModelError("模型要求付费计划，已停止云端调用", code=5035, http_status=status, paid=True)
    if status == 429 and (3036 in codes or not codes):
        return ModelError("免费额度已用完，剩余任务延期到下次重置", code=3036, http_status=status, stop_day=True)
    if 3036 in codes:
        return ModelError("免费额度已用完，剩余任务延期到下次重置", code=3036, http_status=status, stop_day=True)
    retryable = status >= 500 or status == 429
    return ModelError(message, code=codes[0] if codes else None, http_status=status, retryable=retryable)


def extract_text(body: dict) -> str:
    result = body.get("result")
    if isinstance(result, dict):
        if isinstance(result.get("response"), str):
            return result["response"]
        if isinstance(result.get("response"), dict):
            return json.dumps(result["response"], ensure_ascii=False)
    if isinstance(result, str):
        return result
    raise ModelError("模型返回缺少可解析文本")


def usage_tokens(body: dict, prompt: str, output: str) -> tuple[int, int]:
    result = body.get("result") if isinstance(body.get("result"), dict) else {}
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else body.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    inp = usage.get("prompt_tokens") or usage.get("input_tokens")
    out = usage.get("completion_tokens") or usage.get("output_tokens")
    return int(inp or estimate_tokens(prompt)), int(out or estimate_tokens(output))


def run_model(prompt: str, *, transport: Transport | None = None, mock_payload: dict | None = None) -> dict:
    if mock_payload is not None or mock_enabled():
        payload = mock_payload or {"status": "no_match", "rules": []}
        text = json.dumps(payload, ensure_ascii=False)
        inp, out = estimate_tokens(prompt), estimate_tokens(text)
        return {
            "text": text,
            "parsed": payload if isinstance(payload, dict) else parse_model_text(text),
            "neurons": estimate_neurons(inp, out),
            "input_tokens": inp,
            "output_tokens": out,
            "mock": True,
        }
    account, token = credentials()
    if not account or not token:
        raise ModelError("未配置 Cloudflare 令牌", auth=True)
    if not free_enabled():
        raise ModelError("未确认 Workers Free，云端调用保持关闭")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {
        "messages": [
            {"role": "system", "content": "You extract structured policy parameters. Return JSON only."},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": MAX_OUTPUT_TOKENS,
        "temperature": 0,
        "response_format": {"type": "json_schema", "json_schema": SCHEMA},
    }
    status, body = (transport or default_transport)(endpoint(account), headers, payload)
    if status >= 400 or body.get("success") is False:
        raise classify_error(status, body)
    text = extract_text(body)
    parsed = parse_model_text(text)
    inp, out = usage_tokens(body, prompt, text)
    return {
        "text": text,
        "parsed": parsed,
        "neurons": estimate_neurons(inp, out),
        "input_tokens": inp,
        "output_tokens": out,
        "mock": False,
    }
