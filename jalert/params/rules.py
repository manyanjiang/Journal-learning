"""Local rule extraction for quantities, ratios, durations and exceptions."""
from __future__ import annotations

import re

from .ids import candidate_id

PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
YEAR = re.compile(r"(20\d{2})\s*年")
HOURS = re.compile(r"(\d+(?:\.\d+)?)\s*小时")
RATIO_HINT = re.compile(r"占(.+?)(?:不得低于|不低于|至少|应达到|达到)\s*(\d+(?:\.\d+)?)\s*%")
STORAGE_RATIO = re.compile(r"装机功率的\s*(\d+(?:\.\d+)?)\s*%")
DURATION_MIN = re.compile(r"(?:持续放电时间)?不少于\s*(\d+(?:\.\d+)?)\s*小时")
DURATION_ENC = re.compile(r"鼓励.+?延长至\s*(\d+(?:\.\d+)?)\s*小时")
EXCEPTION = re.compile(r"([^。；;]{1,20}?)除外")
SUBSIDY = re.compile(r"(?:补助|补贴|抵免).{0,12}?(\d+(?:\.\d+)?)\s*%|(\d+(?:\.\d+)?)\s*%予以补助")


def _base(rule: dict, segment_id: str, quote: str) -> dict:
    rule.setdefault("effective_to", None)
    rule.setdefault("date_precision", "year" if rule.get("effective_from") else None)
    rule.setdefault("conditions", [])
    rule.setdefault("exceptions", [])
    rule.setdefault("evidence", [{"segment_id": segment_id, "quote": quote[:80]}])
    rule["source_type"] = "规则提取"
    rule["review_state"] = "待审核"
    return rule


def extract_rules(doc: dict, run_id: str = "rules") -> list[dict]:
    found: list[dict] = []
    year = None
    region = doc.get("region") or ""
    blob = doc.get("text") or ""
    year_hit = YEAR.search(blob)
    if year_hit:
        year = year_hit.group(1)
    exceptions = [m.group(1).strip("，, ") for m in EXCEPTION.finditer(blob)]
    subject = "新增示范项目" if "示范项目" in blob else ("新增光伏项目" if "光伏项目" in blob else "")

    for seg in doc.get("segments") or []:
        text = seg["text"]
        sid = seg["segment_id"]
        for match in RATIO_HINT.finditer(text):
            denom = match.group(1).strip()
            raw = match.group(2) + "%"
            value = float(match.group(2)) / 100
            key = "self_use_load_min" if "用电" in denom else "self_use_generation_min" if "发电" in denom else "target_share"
            found.append(_base({
                "parameter_key": key,
                "subject": subject or None,
                "region": region or None,
                "technology": None,
                "modality": "强制" if re.search(r"不得|须|应", text) else "说明",
                "operator": ">=",
                "raw_value": raw,
                "value": value,
                "unit": "ratio",
                "numerator": "年度自用电量" if "自用" in text else None,
                "denominator": denom,
                "period": "年" if "年" in text else None,
                "effective_from": year,
                "exceptions": exceptions[:],
            }, sid, match.group(0)))
        storage = STORAGE_RATIO.search(text)
        if storage:
            found.append(_base({
                "parameter_key": "storage_power_ratio",
                "subject": subject or "新增光伏项目",
                "region": region or None,
                "modality": "强制",
                "operator": "=",
                "raw_value": storage.group(1) + "%",
                "value": float(storage.group(1)) / 100,
                "unit": "ratio",
                "numerator": "配套储能功率",
                "denominator": "装机功率",
                "period": None,
                "effective_from": year,
            }, sid, storage.group(0)))
        duration = DURATION_MIN.search(text)
        if duration:
            found.append(_base({
                "parameter_key": "storage_duration_h",
                "subject": subject or "新增光伏项目",
                "region": region or None,
                "modality": "强制",
                "operator": ">=",
                "raw_value": duration.group(1) + "小时",
                "value": float(duration.group(1)),
                "unit": "h",
                "effective_from": year,
            }, sid, duration.group(0)))
        encouraged = DURATION_ENC.search(text)
        if encouraged:
            found.append(_base({
                "parameter_key": "storage_duration_h",
                "subject": subject or "新增光伏项目",
                "region": region or None,
                "modality": "鼓励",
                "operator": "=",
                "raw_value": encouraged.group(1) + "小时",
                "value": float(encouraged.group(1)),
                "unit": "h",
                "effective_from": year,
            }, sid, encouraged.group(0)))
        subsidy = SUBSIDY.search(text)
        if subsidy:
            raw_n = subsidy.group(1) or subsidy.group(2)
            found.append(_base({
                "parameter_key": "subsidy_rate",
                "subject": subject or None,
                "region": region or None,
                "modality": "允许",
                "operator": "=",
                "raw_value": raw_n + "%",
                "value": float(raw_n) / 100,
                "unit": "ratio",
                "effective_from": year,
            }, sid, subsidy.group(0)))
        if not found:
            for pct in PERCENT.finditer(text):
                found.append(_base({
                    "parameter_key": "target_share",
                    "subject": subject or None,
                    "region": region or None,
                    "modality": "规划目标" if "目标" in text or "达到" in text else "说明",
                    "operator": "=",
                    "raw_value": pct.group(1) + "%",
                    "value": float(pct.group(1)) / 100,
                    "unit": "ratio",
                    "effective_from": year,
                }, sid, pct.group(0)))
            for hour in HOURS.finditer(text):
                if DURATION_MIN.search(text) or DURATION_ENC.search(text):
                    continue
                found.append(_base({
                    "parameter_key": "storage_duration_h",
                    "subject": subject or None,
                    "region": region or None,
                    "modality": "说明",
                    "operator": "=",
                    "raw_value": hour.group(1) + "小时",
                    "value": float(hour.group(1)),
                    "unit": "h",
                    "effective_from": year,
                }, sid, hour.group(0)))

    unique = []
    seen = set()
    for i, rule in enumerate(found, 1):
        stamp = (rule.get("parameter_key"), rule.get("raw_value"), rule.get("denominator"), rule.get("modality"))
        if stamp in seen:
            continue
        seen.add(stamp)
        rule["candidate_id"] = candidate_id(run_id, i)
        unique.append(rule)
    return unique
