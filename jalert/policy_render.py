"""Render the policy tracker page from domestic, international and historical records."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path(__file__).with_name("policy.html")
SOURCES = [
    ROOT / "state/policy_cn.json",
    ROOT / "state/policy_intl.json",
    ROOT / "state/policy_history.json",
]


def load_rows() -> list[dict]:
    rows: dict[str, dict] = {}
    for path in SOURCES:
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            url = row.get("url")
            if not url:
                continue
            previous = rows.get(url)
            if previous:
                topics = list(dict.fromkeys((previous.get("topics") or []) + (row.get("topics") or [])))
                merged = {**previous, **row, "topics": topics}
                rows[url] = merged
            else:
                rows[url] = row
    return sorted(rows.values(), key=lambda r: (r.get("date") or "", r.get("title") or ""), reverse=True)


def render(out_path: Path) -> Path:
    payload = json.dumps(load_rows(), ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    html = TEMPLATE.read_text(encoding="utf-8").replace("__POLICIES__", payload)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8", newline="\n")
    return out_path


if __name__ == "__main__":
    target = ROOT / "docs/preview/policy/index.html"
    print(render(target), "records", len(load_rows()))
