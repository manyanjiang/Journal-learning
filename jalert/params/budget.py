"""UTC daily budget for free Workers AI neurons and request counts."""
from __future__ import annotations

from datetime import datetime, timezone

SOFT_NEURONS = 7000
MAX_REQUESTS = 12
INPUT_RATE = 26668  # neurons per million input tokens
OUTPUT_RATE = 204805  # neurons per million output tokens
MAX_OUTPUT_TOKENS = 1200


def utc_today(now: datetime | None = None) -> str:
    stamp = now or datetime.now(timezone.utc)
    return stamp.astimezone(timezone.utc).date().isoformat()


def estimate_tokens(text: str) -> int:
    # Conservative: CJK ~1 token/char, otherwise ~4 chars/token.
    if not text:
        return 1
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    other = max(len(text) - cjk, 0)
    return max(cjk + (other + 3) // 4, 1)


def estimate_neurons(input_tokens: int, output_tokens: int) -> float:
    return input_tokens * INPUT_RATE / 1_000_000 + output_tokens * OUTPUT_RATE / 1_000_000


def empty_ledger(day: str | None = None) -> dict:
    return {
        "utc_date": day or utc_today(),
        "neurons": 0.0,
        "requests": 0,
        "stopped": False,
        "stop_reason": "",
        "calls": [],
    }


def roll_ledger(ledger: dict, day: str | None = None) -> dict:
    today = day or utc_today()
    if not ledger or ledger.get("utc_date") != today:
        return empty_ledger(today)
    ledger.setdefault("calls", [])
    return ledger


def can_spend(ledger: dict, input_tokens: int, output_tokens: int = MAX_OUTPUT_TOKENS) -> tuple[bool, str]:
    if ledger.get("stopped"):
        return False, ledger.get("stop_reason") or "当日云端调用已停止"
    if ledger.get("requests", 0) >= MAX_REQUESTS:
        return False, "已达每日最多 12 次模型请求"
    reserved = estimate_neurons(input_tokens, output_tokens)
    if ledger.get("neurons", 0) + reserved > SOFT_NEURONS:
        return False, "下一次调用会超过每日 7000 Neurons 软预算"
    return True, ""


def record_call(ledger: dict, *, neurons: float, ok: bool, reason: str = "") -> dict:
    ledger["requests"] = int(ledger.get("requests") or 0) + 1
    ledger["neurons"] = float(ledger.get("neurons") or 0) + float(neurons)
    ledger["calls"].append({"ok": ok, "neurons": round(neurons, 3), "reason": reason})
    return ledger


def stop_day(ledger: dict, reason: str) -> dict:
    ledger["stopped"] = True
    ledger["stop_reason"] = reason
    return ledger
