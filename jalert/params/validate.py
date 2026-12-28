"""Validate extraction payloads without silently repairing predictions."""
from __future__ import annotations

import json
from pathlib import Path

DICT = json.loads(Path(__file__).with_name("dictionary.json").read_text(encoding="utf-8"))
KEYS = {item["key"] for item in DICT["fields"]}
UNITS = {item["key"]: set(item["units"]) for item in DICT["fields"]}


def validate_payload(payload: dict, *, policy_id: str, source_version: str, segment_ids: set[str]) -> list[str]:
    errors = []
    if not isinstance(payload, dict):
        return ["返回结果不是 JSON 对象"]
    if payload.get("policy_id") != policy_id:
        errors.append("policy_id 与当前文件不一致")
    if payload.get("source_version") != source_version:
        errors.append("source_version 与当前正文版本不一致")
    rules = payload.get("rules")
    if rules is None:
        errors.append("缺少 rules")
        return errors
    if not isinstance(rules, list):
        errors.append("rules 必须是数组")
        return errors
    for i, rule in enumerate(rules, 1):
        prefix = f"第{i}条"
        if not isinstance(rule, dict):
            errors.append(f"{prefix}不是对象")
            continue
        key = rule.get("parameter_key")
        if key not in KEYS:
            errors.append(f"{prefix}参数键不在字典中")
        unit = rule.get("unit")
        if key in UNITS and UNITS[key] and unit not in UNITS[key]:
            errors.append(f"{prefix}单位不在允许范围")
        value = rule.get("value")
        if unit == "ratio" and value is not None and not (0 <= float(value) <= 1):
            errors.append(f"{prefix}比例超出 0—1")
        evidence = rule.get("evidence") or []
        if not evidence:
            errors.append(f"{prefix}缺少证据")
        for item in evidence:
            sid = (item or {}).get("segment_id")
            if sid not in segment_ids:
                errors.append(f"{prefix}证据段号无效: {sid}")
            quote = (item or {}).get("quote") or ""
            if not quote:
                errors.append(f"{prefix}缺少原文短引")
    return errors


def parse_model_text(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw.split("\n", 1)[-1]
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("模型返回中没有 JSON 对象")
    return json.loads(raw[start : end + 1])
