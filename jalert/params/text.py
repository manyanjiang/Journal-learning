"""Collect usable source text and stable segments from a policy record."""
from __future__ import annotations

from .ids import normalize_text, policy_id, source_version


def source_text(row: dict) -> str:
    body = (row.get("body") or "").strip()
    if body:
        return body
    paragraphs = row.get("paragraphs") or []
    if paragraphs:
        return "\n".join(str(p).strip() for p in paragraphs if str(p).strip())
    return ""


def segments(text: str) -> list[dict]:
    parts = [normalize_text(p) for p in (text or "").splitlines()]
    parts = [p for p in parts if p]
    if not parts and text:
        parts = [normalize_text(text)]
    return [{"segment_id": f"P{i:02d}", "text": part} for i, part in enumerate(parts, 1)]


def document_state(row: dict) -> dict:
    text = source_text(row)
    missing = not text
    return {
        "policy_id": policy_id(row.get("url") or ""),
        "url": row.get("url") or "",
        "title": row.get("title") or "",
        "region": row.get("region") or "",
        "text": text,
        "missing_source": missing,
        "source_version": source_version(text) if text else "",
        "segments": segments(text) if text else [],
        "language": "zh" if any("\u4e00" <= ch <= "\u9fff" for ch in text) else "en",
    }
