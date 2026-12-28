"""Manual parameter extraction for selected policies. Failures never block policy updates."""
from __future__ import annotations

import argparse
import json
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path

from . import DICT_VERSION, MODEL_ID, PROMPT_VERSION
from .budget import can_spend, estimate_tokens, record_call, roll_ledger, stop_day, utc_today
from .cloudflare import ModelError, credentials, free_enabled, mock_enabled, run_model
from .export import public_index
from .ids import candidate_id, policy_id, task_key
from .prompt import build_prompt
from .rules import extract_rules
from .store import ROOT, load, save
from .text import document_state
from .validate import validate_payload

SOURCES = [
    ROOT / "state/policy_cn.json",
    ROOT / "state/policy_intl.json",
    ROOT / "state/policy_history.json",
]
BACKFILL_LIMIT = 2


def load_policies() -> list[dict]:
    rows: dict[str, dict] = {}
    for path in SOURCES:
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            url = row.get("url")
            if url:
                rows[url] = {**rows.get(url, {}), **row}
    return list(rows.values())


def historical_params(row: dict) -> list[dict]:
    items = []
    for i, param in enumerate(row.get("params") or [], 1):
        items.append({
            "name": param.get("name"),
            "value": param.get("value"),
            "source": param.get("source") or "",
            "source_type": "历史收录",
            "review_state": "历史收录",
            "candidate_id": f"hist-{i:03d}",
        })
    return items


def classify_source(doc: dict, row: dict) -> str:
    text = doc.get("text") or ""
    attachments = row.get("attachments") or []
    if not text:
        return "待补原文"
    if text.lower().endswith(".pdf") and len(text) < 80:
        return "待补原文"
    if attachments and not text:
        return "待补原文"
    if len(text) < 40 and (row.get("summary") or ""):
        return "待补原文"
    return ""


def merge_candidates(rule_items: list[dict], model_items: list[dict], run_id: str) -> list[dict]:
    merged = []
    for i, rule in enumerate(rule_items + model_items, 1):
        item = dict(rule)
        item["candidate_id"] = item.get("candidate_id") or candidate_id(run_id, i)
        item["review_state"] = "待审核"
        merged.append(item)
    return merged


def should_call_model() -> tuple[bool, str]:
    if mock_enabled():
        return True, "mock"
    if not free_enabled():
        return False, "未确认免费计划，云端调用关闭"
    account, token = credentials()
    if not account or not token:
        return False, "缺令牌"
    return True, ""


def parse_selection(text: str) -> list[str]:
    items = []
    for part in (text or "").replace(",", "\n").splitlines():
        value = part.strip()
        if value and value not in items:
            items.append(value)
    return items


def selected_match(row: dict, selected: set[str]) -> bool:
    url = (row.get("url") or "").strip()
    return url in selected or policy_id(url) in selected


def kept_record(row: dict, versions: dict, queue: dict) -> dict:
    doc = document_state(row)
    prev = versions.get(doc["policy_id"]) or {}
    missing = classify_source(doc, row)
    if prev.get("source_version") == doc["source_version"]:
        return {
            "policy_id": doc["policy_id"],
            "url": doc["url"],
            "title": doc["title"],
            "source_version": doc["source_version"],
            "missing_source": bool(missing),
            "historical": historical_params(row),
            "candidates": prev.get("candidates") or [],
            "status": (queue.get(doc["policy_id"]) or {}).get("status") or prev.get("status") or "未分析",
            "coverage": prev.get("coverage") or "none",
        }
    status = missing or ("需复核" if prev else "未分析")
    return {
        "policy_id": doc["policy_id"],
        "url": doc["url"],
        "title": doc["title"],
        "source_version": doc["source_version"],
        "missing_source": bool(missing),
        "historical": historical_params(row),
        "candidates": prev.get("candidates") or [],
        "status": status,
        "coverage": prev.get("coverage") or "none",
        "reason": missing or "",
    }


def process_one(row: dict, *, versions: dict, queue: dict, ledger: dict, runs: list, mock_payloads: dict | None, allow_model: bool, reason: str, backfill: bool, force: bool = False) -> dict:
    doc = document_state(row)
    pid = doc["policy_id"]
    previous = versions.get(pid) or {}
    status_hint = classify_source(doc, row)
    record = {
        "policy_id": pid,
        "url": doc["url"],
        "title": doc["title"],
        "source_version": doc["source_version"],
        "missing_source": bool(status_hint),
        "historical": historical_params(row),
        "candidates": [],
        "status": status_hint or "待审核",
        "coverage": "none" if status_hint else "partial",
        "reason": status_hint,
        "is_new": previous.get("source_version") != doc["source_version"],
        "needs_review": previous.get("source_version") not in {"", None, doc["source_version"]},
    }
    if status_hint:
        queue[pid] = {"status": status_hint, "source_version": doc["source_version"], "reason": status_hint}
        versions[pid] = {"url": doc["url"], "source_version": doc["source_version"], "status": status_hint}
        return record

    key = task_key(pid, doc["source_version"], "full", MODEL_ID, PROMPT_VERSION, DICT_VERSION)
    done = (queue.get(pid) or {}).get("task_key") == key and (queue.get(pid) or {}).get("status") in {"待审核", "已完成规则"}
    if not force and done and previous.get("source_version") == doc["source_version"]:
        old = previous.get("candidates") or []
        record["candidates"] = old
        record["status"] = previous.get("status") or "待审核"
        record["coverage"] = previous.get("coverage") or "rules"
        record["is_new"] = False
        return record

    run_id = f"run-{utc_today()}-{pid[-6:]}"
    rules = extract_rules(doc, run_id=run_id)
    model_rules = []
    model_status = "skipped"
    model_reason = reason
    called = False

    if allow_model and ledger.get("stopped"):
        model_status = "待额度"
        model_reason = ledger.get("stop_reason") or "当日云端调用已停止"
        record["status"] = "待额度"
    elif allow_model:
        prompt = build_prompt(doc, run_id)
        ok, budget_reason = can_spend(ledger, estimate_tokens(prompt))
        if not ok:
            model_status = "待额度"
            model_reason = budget_reason
            record["status"] = "待额度"
        else:
            payload = None
            if mock_payloads is not None:
                payload = mock_payloads.get(doc["url"]) or mock_payloads.get(pid) or {
                    "run_id": run_id,
                    "policy_id": pid,
                    "source_version": doc["source_version"],
                    "scope_id": "full",
                    "status": "no_match",
                    "rules": [],
                }
            attempts = 0
            while attempts < 2:
                attempts += 1
                try:
                    result = run_model(prompt, mock_payload=payload if mock_enabled() or payload is not None else None)
                    called = True
                    record_call(ledger, neurons=result["neurons"], ok=True)
                    parsed = result["parsed"]
                    if not isinstance(parsed, dict):
                        raise ValueError("模型返回不是 JSON 对象")
                    parsed["run_id"] = run_id
                    parsed["policy_id"] = pid
                    parsed["source_version"] = doc["source_version"]
                    parsed.setdefault("scope_id", "full")
                    errors = validate_payload(
                        parsed,
                        policy_id=pid,
                        source_version=doc["source_version"],
                        segment_ids={s["segment_id"] for s in doc["segments"]},
                    )
                    if errors:
                        model_status = "提取异常"
                        model_reason = "；".join(errors)
                        if attempts < 2:
                            continue
                    else:
                        model_rules = parsed.get("rules") or []
                        for i, item in enumerate(model_rules, 1):
                            item["source_type"] = "模型提取"
                            item["review_state"] = "待审核"
                            item["candidate_id"] = candidate_id(run_id + "-m", i)
                        model_status = parsed.get("status") or "ok"
                        model_reason = ""
                    break
                except ModelError as exc:
                    called = True
                    record_call(ledger, neurons=0, ok=False, reason=str(exc))
                    model_reason = str(exc)
                    if exc.stop_day:
                        stop_day(ledger, str(exc))
                        model_status = "待额度"
                        break
                    if exc.paid:
                        stop_day(ledger, str(exc))
                        model_status = "提取异常"
                        break
                    if exc.auth:
                        stop_day(ledger, str(exc))
                        model_status = "提取异常"
                        break
                    if not exc.retryable or attempts >= 2:
                        model_status = "提取异常"
                        break
                except Exception as exc:  # noqa: BLE001
                    called = True
                    record_call(ledger, neurons=0, ok=False, reason=str(exc)[:200])
                    model_reason = "模型输出无效"
                    if attempts >= 2:
                        model_status = "提取异常"
                        break
    else:
        model_status = "queued"
        model_reason = reason or "云端调用关闭，仅保留规则候选"

    candidates = merge_candidates(rules, model_rules, run_id)
    record["candidates"] = candidates
    if model_status == "待额度":
        record["status"] = "待额度"
        record["coverage"] = "rules"
    elif model_status == "提取异常":
        record["status"] = "提取异常"
        record["coverage"] = "rules" if rules else "none"
    elif not allow_model:
        record["status"] = "待审核" if candidates else "待审核"
        record["coverage"] = "rules"
        record["reason"] = model_reason
    else:
        record["status"] = "待审核"
        record["coverage"] = "full" if model_status in {"ok", "no_match"} else "partial"
    record["reason"] = record.get("reason") or model_reason
    if record["needs_review"]:
        record["status"] = "需复核" if record["status"] == "待审核" else record["status"]

    queue[pid] = {
        "status": record["status"],
        "source_version": doc["source_version"],
        "task_key": key if record["status"] in {"待审核", "需复核"} and record["coverage"] == "full" else "",
        "reason": record.get("reason") or "",
        "called": called,
        "backfill": backfill,
    }
    versions[pid] = {
        "url": doc["url"],
        "source_version": doc["source_version"],
        "status": record["status"],
        "coverage": record["coverage"],
        "candidates": candidates,
    }
    runs.append({
        "run_id": run_id,
        "policy_id": pid,
        "source_version": doc["source_version"],
        "model": MODEL_ID if called else "rules-only",
        "prompt_version": PROMPT_VERSION,
        "dictionary_version": DICT_VERSION,
        "status": record["status"],
        "coverage": record["coverage"],
        "source": "mock" if mock_enabled() else ("model" if called else "rules"),
        "time": datetime.now(timezone.utc).isoformat(),
        "recomputable": True,
    })
    return record


def run_pipeline(*, policies: list[dict] | None = None, mock_payloads: dict | None = None, persist: bool = True, selected: list[str] | None = None) -> dict:
    report = {
        "new": 0,
        "queued": 0,
        "calls": 0,
        "neurons": 0.0,
        "errors": [],
        "mock": mock_enabled() or mock_payloads is not None,
        "updated": datetime.now(timezone.utc).isoformat(),
    }
    try:
        rows = policies if policies is not None else load_policies()
        versions = load("versions.json", {})
        queue = load("queue.json", {})
        ledger = roll_ledger(load("ledger.json", {}))
        runs = load("runs.json", [])
        allow_model, reason = should_call_model()
        backfill_on = os.environ.get("CEPE_BACKFILL_ENABLED", "").strip().lower() == "true"
        docs = []
        fresh, backlog, historical = [], [], []
        first_run = not versions
        if selected is not None:
            wanted = set(selected)
            chosen = []
            for row in rows:
                if selected_match(row, wanted):
                    chosen.append(row)
                else:
                    docs.append(kept_record(row, versions, queue))
            if not chosen:
                report["errors"].append({"reason": "没有匹配到要分析的文件"})
            start_requests = int(ledger.get("requests") or 0)
            for row in chosen:
                item = process_one(
                    row,
                    versions=versions,
                    queue=queue,
                    ledger=ledger,
                    runs=runs,
                    mock_payloads=mock_payloads,
                    allow_model=allow_model,
                    reason=reason,
                    backfill=False,
                    force=True,
                )
                docs.append(item)
                if item.get("is_new"):
                    report["new"] += 1
                if item.get("status") in {"待额度", "待补原文", "提取异常", "待补提", "未分析"}:
                    report["queued"] += 1
                if item.get("reason"):
                    report["errors"].append({"policy_id": item["policy_id"], "reason": item["reason"]})
            report["neurons"] = ledger.get("neurons", 0)
            report["calls"] = int(ledger.get("requests") or 0) - start_requests
            index = public_index(docs, report["updated"])
            index["report"] = {
                "new": report["new"],
                "queued": report["queued"],
                "calls": report["calls"],
                "neurons": round(float(report["neurons"] or 0), 3),
                "errors": report["errors"][:20],
                "mock": report["mock"],
                "model_enabled": allow_model,
                "reason": reason,
            }
            if persist:
                save("versions.json", versions)
                save("queue.json", queue)
                save("ledger.json", ledger)
                save("runs.json", runs[-500:])
                save("index.json", index)
            report["index"] = index
            report["ledger"] = ledger
            report["queue"] = queue
            return report
        for row in rows:
            doc = document_state(row)
            prev = versions.get(doc["policy_id"]) or {}
            qinfo = queue.get(doc["policy_id"]) or {}
            qstat = qinfo.get("status")
            unfinished_model = allow_model and qstat in {"待审核", "需复核"} and not qinfo.get("called") and not qinfo.get("task_key")
            if not prev:
                (historical if first_run else fresh).append(row)
            elif prev.get("source_version") != doc["source_version"]:
                fresh.append(row)
            elif qstat in {"待额度", "提取异常", "待补原文", ""}:
                backlog.append(row)
            elif qstat == "待补提" and backfill_on:
                backlog.append(row)
            elif qstat == "待补提":
                docs.append(process_one(row, versions=versions, queue=queue, ledger=ledger, runs=runs, mock_payloads=mock_payloads, allow_model=False, reason="历史补提默认关闭，仅保留规则候选", backfill=True))
            elif unfinished_model:
                backlog.append(row)
            else:
                docs.append(process_one(row, versions=versions, queue=queue, ledger=ledger, runs=runs, mock_payloads=mock_payloads, allow_model=False, reason="已完成，跳过", backfill=False))
        # New/revised first, then leftover queue. Historical model backfill stays off unless enabled.
        model_rows = fresh + [r for r in backlog if r not in fresh]
        backfill_rows = []
        rule_only_rows = []
        if first_run or historical:
            if backfill_on:
                pending_hist = [r for r in historical if r not in model_rows]
                backfill_rows = pending_hist[:BACKFILL_LIMIT]
                rule_only_rows = pending_hist[BACKFILL_LIMIT:]
            else:
                rule_only_rows = [r for r in historical if r not in model_rows]
        start_requests = int(ledger.get("requests") or 0)
        for row in model_rows + backfill_rows:
            item = process_one(
                row,
                versions=versions,
                queue=queue,
                ledger=ledger,
                runs=runs,
                mock_payloads=mock_payloads,
                allow_model=allow_model,
                reason=reason,
                backfill=row in backfill_rows,
            )
            docs.append(item)
            if item.get("is_new"):
                report["new"] += 1
            if item.get("status") in {"待额度", "待补原文", "提取异常", "待补提"}:
                report["queued"] += 1
            if item.get("reason"):
                report["errors"].append({"policy_id": item["policy_id"], "reason": item["reason"]})
        for row in rule_only_rows:
            item = process_one(
                row,
                versions=versions,
                queue=queue,
                ledger=ledger,
                runs=runs,
                mock_payloads=mock_payloads,
                allow_model=False,
                reason="历史补提默认关闭，仅保留规则候选",
                backfill=True,
            )
            if item.get("status") not in {"待补原文", "提取异常"}:
                item["status"] = "待补提" if not item.get("candidates") else item["status"]
                queue[item["policy_id"]] = {
                    **(queue.get(item["policy_id"]) or {}),
                    "status": "待补提",
                    "reason": "历史补提默认关闭，仅保留规则候选",
                }
            docs.append(item)
            report["queued"] += 1
        report["neurons"] = ledger.get("neurons", 0)
        report["calls"] = int(ledger.get("requests") or 0) - start_requests
        index = public_index(docs, report["updated"])
        index["report"] = {
            "new": report["new"],
            "queued": report["queued"],
            "calls": report["calls"],
            "neurons": round(float(report["neurons"] or 0), 3),
            "errors": report["errors"][:20],
            "mock": report["mock"],
            "model_enabled": allow_model,
            "reason": reason,
        }
        if persist:
            save("versions.json", versions)
            save("queue.json", queue)
            save("ledger.json", ledger)
            save("runs.json", runs[-500:])
            save("index.json", index)
        report["index"] = index
        report["ledger"] = ledger
        report["queue"] = queue
        return report
    except Exception as exc:  # noqa: BLE001
        report["errors"].append({"reason": str(exc), "trace": traceback.format_exc()[-500:]})
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze selected policy files")
    parser.add_argument("--files", default="", help="政策 URL 或 policy_id，逗号或换行分隔")
    parser.add_argument("--files-from", default="", help="包含待分析文件清单的文本路径")
    args = parser.parse_args()
    text = args.files or os.environ.get("CEPE_ANALYZE_FILES", "")
    if args.files_from:
        text = Path(args.files_from).read_text(encoding="utf-8")
    selected = parse_selection(text) if (args.files or args.files_from or os.environ.get("CEPE_ANALYZE_FILES")) else None
    if selected is not None and not selected:
        print("params extract: no files selected", flush=True)
        return 1
    report = run_pipeline(selected=selected)
    print(
        "params extract:",
        "new", report.get("new"),
        "queued", report.get("queued"),
        "calls", report.get("calls"),
        "neurons", report.get("neurons"),
        "errors", len(report.get("errors") or []),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
