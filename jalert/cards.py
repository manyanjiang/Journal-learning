"""Static card-wall page: every report in ``reports/`` becomes one HTML file.

Why re-parse the Markdown instead of keeping a second database: the ``reports/``
directory already *is* the archive (``output.keep_days`` prunes it, nothing else
does), and a full rebuild of a year of reports takes a few hundred milliseconds.
Deriving the page from them means the page can never drift out of sync with the
reports, and a failed fetch never leaves it half-written.

The emitted file is deliberately self-contained - no CDN, no webfont, no image
host, no external request of any kind. That keeps it working when opened
straight from disk via ``file://`` and makes it publishable by GitHub Pages
exactly as written.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from .score import TIER_TITLES
from .ai import LABEL, application

#: Report section headings (``## 必读（16）``) keyed by tier id.
TIER_SECTIONS = {title: tier for tier, title in TIER_TITLES.items()}

#: Journal -> short badge label. Long names would wrap and wreck the cover.
JOURNAL_ABBR = {
    "Proceedings of the National Academy of Sciences": "PNAS",
    "Annual Review of Environment and Resources": "Annu Rev Environ Resour",
    "Atmospheric Chemistry and Physics": "ACP",
    "Atmospheric Environment": "Atmos Environ",
    "Remote Sensing of Environment": "RSE",
    "Environmental Science & Technology": "ES&T",
    "Environmental Research Letters": "ERL",
    "Geophysical Research Letters": "GRL",
    "Journal of Geophysical Research: Atmospheres": "JGR-A",
    "Science Advances": "Sci Adv",
    "Nature Communications": "Nat Commun",
    "Nature Climate Change": "Nat Clim Chang",
    "Nature Geoscience": "Nat Geosci",
    "Nature Sustainability": "Nat Sustain",
    "Nature Cities": "Nat Cities",
}

#: Feeds split subscripts into a separate token ("CO 2", "NO x"), which reads
#: badly in a card title. Repair the common ones.
CHEM_FIXES = (
    ("PM 2.5", "PM2.5"), ("PM 10", "PM10"), ("PM 1", "PM1"),
    ("H 2 O 2", "H₂O₂"), ("N 2 O", "N₂O"), ("CH 4", "CH₄"), ("NH 3", "NH₃"),
    ("CO 2", "CO₂"), ("SO 2", "SO₂"), ("SO 4", "SO₄"), ("NO x", "NOₓ"),
    ("NO 2", "NO₂"), ("NO 3", "NO₃"), ("O 3", "O₃"), ("O 2", "O₂"), ("H 2 O", "H₂O"),
)

_ENTRY_RE = re.compile(r"^\s*###\s+\d+\.\s*\[(.+?)\]\((.+?)\)", re.MULTILINE)
_FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)


def _clean(text: str) -> str:
    """Normalise feed text for display (subscripts, stray punctuation spaces)."""
    if not text:
        return ""
    for src, dst in CHEM_FIXES:
        text = text.replace(src, dst)
    text = re.sub(r"\s+([,;.)\]])", r"\1", text)
    text = re.sub(r"([(\[])\s+", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"\s+:\s+", ": ", text)
    return text.strip()


def _field(block: str, name: str, *, stop: str = "｜") -> str:
    """Read one ``- **名称**：值`` bullet, stopping at the ``｜`` separator."""
    match = re.search(rf"\*\*{name}\*\*：\s*(.+?)(?:\s*{stop}|\s*$)", block, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _sort_date(value: str) -> str:
    """Strip the ``（在线预发表）`` suffix so dates compare as plain ISO strings."""
    return (value or "").split("（")[0].strip()


def parse_report(path: Path) -> tuple[dict, list[dict]]:
    """Parse one Markdown report into ``(meta, entries)``.

    A malformed report yields whatever could be read rather than raising: one
    bad file in a year of archives must not take the whole page down.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    day = path.stem

    meta: dict = {"date": day, "topics": [], "generated": ""}
    front = _FRONTMATTER_RE.match(text)
    body = text
    if front:
        body = text[front.end():]
        for line in front.group(1).splitlines():
            key, _, value = line.partition(":")
            key, value = key.strip(), value.strip()
            if key == "topics":
                meta["topics"] = [t.strip().strip('"') for t in value.strip("[]").split(",") if t.strip()]
            elif key in ("generated", "fetched", "matched", "new_count"):
                meta[key] = value

    entries: list[dict] = []
    # Split on "## <section>" headings; part 0 is the preamble.
    parts = re.split(r"^##\s+(.+?)\s*$", body, flags=re.MULTILINE)
    for index in range(1, len(parts) - 1, 2):
        heading, content = parts[index], parts[index + 1]
        tier = next(
            (t for title, t in TIER_SECTIONS.items() if heading.startswith(title)),
            None,
        )
        if tier is None:
            continue  # e.g. "## 数据源状态"
        for block in re.split(r"^(?=###\s+\d+\.\s)", content, flags=re.MULTILINE):
            match = _ENTRY_RE.match(block)
            if not match:
                continue
            entry = _parse_entry(block, match)
            entry["tier"] = tier
            entry["tierLabel"] = TIER_TITLES[tier]
            entry["reportDate"] = day
            entries.append(entry)
    return meta, entries


def _parse_entry(block: str, match: re.Match) -> dict:
    title, url = _clean(match.group(1)), match.group(2).strip()

    doi = ""
    doi_match = re.search(r"\*\*DOI\*\*：\s*\[(.+?)\]", block)
    if doi_match:
        doi = doi_match.group(1).strip()

    # "**匹配**：空气污染（标题：no2）、遥感（标题：tropomi） ｜ **得分**：27"
    # One article routinely hits several keyword groups at once, and the report
    # joins them with "、". It belongs to *every* one of them - reading only the
    # first label silently drops about a quarter of the classification.
    raw_match = _field(block, "匹配")
    pairs = re.findall(r"([^、]+?)（(标题|摘要)：([^）]*)）", raw_match)
    topics = [label.strip() for label, _, _ in pairs if label.strip()]
    if not topics and raw_match:
        topics = [raw_match.strip()]
    where = "、".join(f"{field}：{term}" for _, field, term in pairs)

    score_text = _field(block, "得分")
    score = int(score_text) if score_text.isdigit() else None

    authors_raw = re.search(r"\*\*作者\*\*：\s*(.+?)\s*$", block, re.MULTILINE)
    authors_text = _clean(authors_raw.group(1)) if authors_raw else ""
    more = authors_text.endswith("等")
    authors = [a.strip() for a in re.sub(r"\s*等\s*$", "", authors_text).split(",") if a.strip()]

    abstract = " ".join(q.strip() for q in re.findall(r"^>\s?(.+)$", block, re.MULTILINE)).strip()

    journal = _field(block, "期刊")
    return {
        "title": title,
        "url": url,
        "doi": doi,
        "journal": journal,
        "jabbr": JOURNAL_ABBR.get(journal, journal or "—"),
        "pubdate": _field(block, "日期"),
        # ``topic`` is the primary label (the first group that hit, i.e. config
        # order) and drives the cover chip and the section grouping; ``topics``
        # carries every match and drives filtering.
        "topic": topics[0] if topics else "其他",
        "topics": topics or ["其他"],
        "matchTerm": pairs[0][2].strip() if pairs else "",
        "matchWhere": where,
        "score": score,
        "authors": authors,
        "authorMore": more,
        "abstract": _clean(abstract),
        "abstractTruncated": abstract.endswith(" …"),
    }


def collect(reports_dir: Path, topic_labels: list[str] | None = None,
            journal_order: list[str] | None = None
            ) -> tuple[list[dict], list[dict], list[str]]:
    """Parse every report into ``(articles, reports, topics)``.

    Reports are walked newest first and an article is kept only on its first
    sighting, so a paper that shows up in several days' reports appears once,
    with the freshest metadata.

    When ``journal_order`` is supplied, it is also the allowlist for articles;
    this keeps reports from journals removed from the current config out of the
    current card wall. ``topic_labels`` is ``config.json``'s keyword order and wins outright. That
    matters when a topic has just been added: no report on disk mentions it yet,
    but it still has to get a tab, otherwise the category is invisible until the
    next report happens to contain it. Labels seen only in the reports are
    appended afterwards, so a report from an older config still renders.
    """
    # rglob, not glob: a day is now one top-level file plus one file per
    # discipline subdirectory. Sorting by stem keeps days in order regardless
    # of which folder a file sits in.
    paths = sorted(reports_dir.rglob("*.md"), key=lambda p: p.stem, reverse=True)
    by_day: dict[str, dict] = {}
    articles: list[dict] = []
    topics: list[str] = [t for t in (topic_labels or []) if t]
    seen: dict[str, dict] = {}
    allowed_journals = set(journal_order) if journal_order is not None else None

    for path in paths:
        meta, entries = parse_report(path)
        # Several files share a date now, so the day's row accumulates instead
        # of being appended once per file.
        day = by_day.setdefault(meta["date"], {"date": meta["date"], "generated": "", "count": 0})
        day["generated"] = max(day["generated"], meta.get("generated", "") or "")
        for label in meta.get("topics", []):
            if label and label not in topics:
                topics.append(label)
        for entry in entries:
            if allowed_journals is not None and entry["journal"] not in allowed_journals:
                continue
            key = (entry["doi"] or entry["title"]).lower()
            if key in seen:
                days = seen[key]["reportDates"]
                if meta["date"] not in days:
                    days.append(meta["date"])
                    day["count"] += 1
                continue
            day["count"] += 1
            entry["reportDates"] = [meta["date"]]
            seen[key] = entry
            if LABEL in topics and LABEL not in entry["topics"] and application(entry["title"], entry["abstract"]):
                entry["topics"].append(LABEL)
            for label in entry["topics"]:
                if label != "其他" and label not in topics:
                    topics.append(label)
            articles.append(entry)

    # Sort here as well as in the browser: the ids below are array positions,
    # so they must be handed out *after* the final order is fixed.
    ranks = {name: index for index, name in enumerate(journal_order or [])}
    articles.sort(key=lambda a: (
        -(a["score"] or 0),
        _sort_date(a["pubdate"]),
        -ranks.get(a["journal"], -10000),
    ), reverse=True)
    for index, entry in enumerate(articles):
        entry["id"] = index

    reports = sorted(by_day.values(), key=lambda r: r["date"], reverse=True)
    return articles, reports, topics


# Keep approved title translations attached to stable source identifiers.
TITLE_TRANSLATIONS = {
    "10.1016/j.renene.2026.126815": "可再生能源制氢与二氧化碳捕集一体化系统的性能分析：运行参数和膜特性的作用",
    "10.1038/s41560-026-02109-3": "气候变化重塑风光能源系统的资源充裕性风险与可再生能源最优选址",
    "10.1038/s41558-026-02812-9": "人工智能规模扩张与清洁能源转型争夺关键矿产",
    "10.1073/pnas.2629795123": "从太空量化 AI 数据中心的氮氧化物排放",
    "10.1016/j.jclepro.2026.150064": "中国 AI 时代数据中心的净零路径：能效提升、电网脱碳与余热回收",
    "10.1088/1748-9326/aebbd4": "美国数据中心用电需求对空气质量和健康的空间影响",
    "10.1016/j.apenergy.2026.129487": "算力红利：通过地理解耦匹配全球 AI 余热与居民供暖需求",
    "https://arxiv.org/abs/2612.27511": "用 SamudrACE2 模拟全球耦合气候模型，迈向 CMIP 要求",
    "https://arxiv.org/abs/2612.27690": "通过偏差校正改善 AI 预报：以热浪为例"
}


def build_html(articles: list[dict], reports: list[dict], topics: list[str],
               *, project: str, generated_at: str,
               observations=None, observation_topics=None) -> str:
    """Render both reading tabs from the current daily data."""
    payload = json.dumps([
        {"articles": articles, "reports": reports, "topics": topics},
        {"articles": observations or [], "topics": observation_topics or []},
    ], ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = Path(__file__).with_name("reader.html").read_text(encoding="utf-8")
    return (template.replace("__PROJECT__", html.escape(project))
            .replace("__DATE__", generated_at[:10])
            .replace("/*__DATA__*/", payload))


def write_cards(reports_dir: Path, out_path: Path, *, project: str = "文献日报",
                topic_labels: list[str] | None = None,
                journal_order: list[str] | None = None,
                translations: dict[str, dict[str, str]] | None = None,
                observations=None, observation_topics=None, log=None) -> Path | None:
    """Build the page from ``reports_dir`` into ``out_path``.

    Returns the written path, or ``None`` when there is nothing to publish.
    """
    articles, reports, topics = collect(Path(reports_dir), topic_labels, journal_order)
    if not articles:
        if log:
            log.info("cards page skipped: no reports found in %s", reports_dir)
        return None

    translated_titles = json.loads(Path(__file__).with_name("title_translations.json").read_text(encoding="utf-8"))
    for i, row in enumerate(observations or []):
        row["id"] = i
    for article in articles + (observations or []):
        key = str(article.get("doi") or article.get("url") or article.get("title") or "").lower()
        translation = (translations or {}).get(key, {})
        article["titleZh"] = TITLE_TRANSLATIONS.get(key) or translated_titles.get(key) or translation.get("title", "")
        article["abstractZh"] = translation.get("abstract", "")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    out_path.write_text(
        build_html(articles, reports, topic_labels or topics, project=project, generated_at=generated_at,
                   observations=observations, observation_topics=observation_topics),
        encoding="utf-8",
        newline="\n",
    )
    if log:
        log.info("cards page written: %s (%d articles from %d reports)",
                 out_path, len(articles), len(reports))
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the static card-wall page from reports/")
    parser.add_argument("--reports", default="reports", help="directory holding the Markdown reports")
    parser.add_argument("--out", default="docs/index.html", help="output HTML path")
    parser.add_argument("--project", default="文献日报", help="project name shown in the header")
    parser.add_argument("--config", default="config.json",
                        help="config.json, read only to get the keyword label order")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    topic_labels: list[str] = []
    journal_order: list[str] = []
    cfg_path = Path(args.config)
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            topic_labels = [k.get("label", "") for k in cfg.get("keywords", [])]
            journal_order = [j.get("name", "") for j in cfg.get("journals", [])
                             if j.get("enabled", True)]
        except (OSError, json.JSONDecodeError) as exc:
            print(f"警告：{cfg_path} 读取失败（{exc}），改用日报里的标签顺序。")

    written = write_cards(Path(args.reports), Path(args.out),
                          project=args.project, topic_labels=topic_labels,
                          journal_order=journal_order)
    if written is None:
        print(f"没有在 {args.reports} 找到任何日报，未生成页面。")
        return 1
    print(f"已生成 {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
