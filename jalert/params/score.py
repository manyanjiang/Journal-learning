"""Strict one-to-one scoring of original predictions against frozen gold rules."""
from __future__ import annotations

from .ids import normalize_text

MATCH_FIELDS = [
    "parameter_key",
    "subject",
    "region",
    "modality",
    "operator",
    "value",
    "unit",
    "denominator",
    "effective_from",
    "exceptions",
]


def _norm_value(value):
    if value is None or value == "":
        return None
    try:
        return round(float(value), 6)
    except (TypeError, ValueError):
        return normalize_text(str(value))


def _norm_exceptions(value) -> tuple:
    items = value or []
    if isinstance(items, str):
        items = [items]
    return tuple(sorted(normalize_text(str(x)) for x in items if str(x).strip()))


def signature(rule: dict) -> tuple:
    return (
        rule.get("parameter_key"),
        normalize_text(str(rule.get("subject") or "")),
        normalize_text(str(rule.get("region") or "")),
        rule.get("modality"),
        rule.get("operator"),
        _norm_value(rule.get("value")),
        rule.get("unit"),
        normalize_text(str(rule.get("denominator") or "")),
        str(rule.get("effective_from") or ""),
        _norm_exceptions(rule.get("exceptions")),
    )


def _ratio(num: int, den: int):
    if den == 0:
        return None
    return num / den


def score_rules(gold: list[dict], predictions: list[dict], *, complete: bool = True, failed: bool = False) -> dict:
    if failed:
        return {
            "evaluable": False,
            "reason": "运行失败",
            "gold": len(gold),
            "predictions": len(predictions),
            "tp": 0,
            "fp": 0,
            "fn": 0,
            "precision": None,
            "recall": None,
            "f1": None,
        }
    if not complete:
        return {
            "evaluable": False,
            "reason": "未标完",
            "gold": len(gold),
            "predictions": len(predictions),
            "tp": 0,
            "fp": 0,
            "fn": 0,
            "precision": None,
            "recall": None,
            "f1": None,
        }
    unused_gold = list(range(len(gold)))
    unused_pred = list(range(len(predictions)))
    matches = []
    for gi in list(unused_gold):
        gsig = signature(gold[gi])
        for pi in list(unused_pred):
            if signature(predictions[pi]) == gsig:
                unused_gold.remove(gi)
                unused_pred.remove(pi)
                matches.append({"gold": gi, "pred": pi})
                break
    tp = len(matches)
    fp = len(predictions) - tp
    fn = len(gold) - tp
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    f1 = None if precision is None or recall is None or (precision + recall) == 0 else 2 * precision * recall / (precision + recall)
    if tp == 0 and fp == 0 and fn == 0:
        precision = recall = f1 = None
    errors = []
    for pi in unused_pred:
        errors.append({"type": "FP", "prediction": predictions[pi], "index": pi})
    for gi in unused_gold:
        errors.append({"type": "FN", "gold": gold[gi], "index": gi})
    return {
        "evaluable": True,
        "reason": "",
        "gold": len(gold),
        "predictions": len(predictions),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "matches": matches,
        "errors": errors,
        "coverage_note": "",
    }


def format_pct(value) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.2f}%"
