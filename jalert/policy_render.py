"""Render the policy tracker page from domestic, international and historical records."""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from urllib.parse import urlsplit

from jalert.params.gate import public_gate
from jalert.params.store import load

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path(__file__).with_name("policy.html")
DICT = Path(__file__).with_name("params") / "dictionary.json"
UI = Path(__file__).with_name("params_ui.js")
SOURCES = [
    ROOT / "state/policy_cn.json",
    ROOT / "state/policy_intl.json",
    ROOT / "state/policy_history.json",
]
HISTORY_STATUSES = {"实施中", "存量履约"}
HISTORY_EVIDENCE_HOSTS = {
    "ofgem.gov.uk", "gov.uk", "legislation.gov.uk", "ec.europa.eu", "eur-lex.europa.eu",
    "irs.gov", "canada.ca", "cer.gov.au", "gesetze-im-internet.de", "meti.go.jp",
}


def history_eligible(row: dict) -> bool:
    if (row.get("area") != "国际" or row.get("status") not in HISTORY_STATUSES
            or row.get("kind") in {"征求意见稿", "征求意见", "新闻报道", "官方报道"}
            or not row.get("history") or not (row.get("evidence_note") or "").strip()):
        return False
    try:
        evidence = urlsplit(row.get("evidence") or "")
        verified = date.fromisoformat(row.get("verified") or "")
    except ValueError:
        return False
    host = evidence.hostname or ""
    return (
        date(2015, 1, 1) <= verified <= date.today()
        and evidence.scheme == "https" and evidence.username is None and evidence.password is None
        and bool(evidence.path.strip("/"))
        and any(host == domain or host.endswith("." + domain) for domain in HISTORY_EVIDENCE_HOSTS)
    )


def load_rows() -> list[dict]:
    rows: dict[str, dict] = {}
    for path in SOURCES:
        if not path.exists():
            continue
        for row in json.loads(path.read_text(encoding="utf-8")):
            url = row.get("url")
            if not url:
                continue
            row["history_eligible"] = path == SOURCES[-1] and history_eligible(row)
            row.setdefault("summary_source", url if row.get("summary") else "")
            row.pop("field_reviewed", None)
            previous = rows.get(url)
            if previous:
                topics = list(dict.fromkeys((previous.get("topics") or []) + (row.get("topics") or [])))
                rows[url] = {**previous, **row, "topics": topics}
            else:
                rows[url] = row
    return sorted(rows.values(), key=lambda r: (r.get("date") or "", r.get("title") or ""), reverse=True)


def _embed(data) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render(out_path: Path) -> Path:
    html = TEMPLATE.read_text(encoding="utf-8")
    html = html.replace("__POLICIES__", _embed(load_rows()))
    html = html.replace("__PARAMS__", _embed(load("index.json", {"updated": "", "label": "机器候选，未经核实", "policies": [], "report": {}})))
    html = html.replace("__GATE__", _embed(public_gate()))
    html = html.replace("__DICT__", _embed(json.loads(DICT.read_text(encoding="utf-8"))))
    html = html.replace("__PARAMS_UI__", UI.read_text(encoding="utf-8"))
    preview = "preview" in Path(out_path).as_posix().replace("\\", "/")
    html = html.replace("__PREVIEW__", "true" if preview else "false")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8", newline="\n")
    return out_path


if __name__ == "__main__":
    for target in ("docs/policy/index.html", "docs/preview/policy/index.html"):
        print(render(ROOT / target), "records", len(load_rows()))
