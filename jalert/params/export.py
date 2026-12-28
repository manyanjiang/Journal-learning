"""Public candidate index and research export helpers. Private reviews stay local."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

PUBLIC_RULE_FIELDS = [
    "candidate_id",
    "parameter_key",
    "name",
    "subject",
    "region",
    "modality",
    "operator",
    "raw_value",
    "value",
    "unit",
    "numerator",
    "denominator",
    "period",
    "effective_from",
    "effective_to",
    "date_precision",
    "exceptions",
    "conditions",
    "evidence",
    "source_type",
    "review_state",
]


def public_rule(rule: dict) -> dict:
    item = {key: rule.get(key) for key in PUBLIC_RULE_FIELDS}
    evidence = []
    for ev in rule.get("evidence") or []:
        evidence.append({
            "segment_id": ev.get("segment_id"),
            "quote": (ev.get("quote") or "")[:80],
        })
    item["evidence"] = evidence
    item["review_state"] = "待审核"
    item["label"] = "机器候选，未经核实"
    return item


def public_index(docs: list[dict], updated: str) -> dict:
    policies = []
    for doc in docs:
        policies.append({
            "policy_id": doc["policy_id"],
            "url": doc["url"],
            "title": doc.get("title") or "",
            "source_version": doc.get("source_version") or "",
            "status": doc.get("status") or "",
            "coverage": doc.get("coverage") or "",
            "missing_source": bool(doc.get("missing_source")),
            "updated": updated,
            "candidates": [public_rule(rule) for rule in doc.get("candidates") or []],
            "historical": doc.get("historical") or [],
        })
    return {
        "updated": updated,
        "label": "机器候选，未经核实",
        "policies": policies,
    }


def csv_safe(value) -> str:
    text = "" if value is None else str(value)
    if text[:1] in {"=", "+", "-", "@"}:
        return "'" + text
    return text


def parameters_csv(rows: list[dict]) -> str:
    fields = [
        "policy_id", "source_version", "rule_id", "parameter_key", "subject", "region",
        "operator", "value", "unit", "denominator", "effective_from", "review_state", "source_url",
    ]
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: csv_safe(row.get(k)) if k != "value" else row.get(k) for k in fields})
    return buf.getvalue()


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
