"""Stable identifiers for policies and source versions."""
from __future__ import annotations

import hashlib
import re


def policy_id(url: str) -> str:
    digest = hashlib.sha256((url or "").strip().encode("utf-8")).hexdigest()
    return "p-" + digest[:16]


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def source_version(text: str) -> str:
    digest = hashlib.sha256(normalize_text(text).encode("utf-8")).hexdigest()
    return "v-" + digest[:12]


def candidate_id(run_id: str, index: int) -> str:
    return f"{run_id}-c{index:03d}"


def task_key(policy: str, version: str, scope: str, model: str, prompt: str, dictionary: str) -> str:
    raw = "|".join([policy, version, scope, model, prompt, dictionary])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]
