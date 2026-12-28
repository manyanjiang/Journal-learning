"""JSON persistence for public extraction state."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "state" / "params"


def path(name: str) -> Path:
    STATE.mkdir(parents=True, exist_ok=True)
    return STATE / name


def load(name: str, default):
    file = path(name)
    if not file.exists():
        return default
    return json.loads(file.read_text(encoding="utf-8"))


def save(name: str, data) -> None:
    file = path(name)
    tmp = file.with_suffix(file.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(file)
