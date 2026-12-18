"""Daily AI observation feed, separate from journal articles."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from urllib.parse import quote, urlsplit

from .ai import application
from .cards import build_html
from .fetch import http_request, parse_feed

TOPICS = ["能源与气候", "科学发现", "政策与社会", "科研实践", "重要进展"]


def feeds():
    yield from [
        ("量子位", "https://www.qbitai.com/feed"),
        ("OpenAI", "https://openai.com/news/rss.xml"),
        ("DeepMind", "https://deepmind.google/blog/rss.xml"),
        ("Carbon Brief", "https://www.carbonbrief.org/feed/"),
        ("Microsoft Research", "https://www.microsoft.com/en-us/research/feed/"),
        ("arXiv 预印本", "https://rss.arxiv.org/rss/physics.ao-ph+physics.soc-ph"),
    ]
    for name, sites, terms, region in [
        ("国内机构", "cas.cn cae.cn caict.ac.cn nea.gov.cn nda.gov.cn most.gov.cn tsinghua.edu.cn baai.ac.cn shlab.org.cn", "人工智能 OR 算力 OR 大模型", "CN"),
        ("科研实践", "jiqizhixin.com qbitai.com edu.cn", "AI 科研 OR AI 文献 OR AI 数据分析", "CN"),
        ("国际机构", "iea.org irena.org oecd.org imf.org worldbank.org unep.org undp.org hai.stanford.edu", "AI OR data centers", "US"),
        ("科研动态", "news.mit.edu research.google anthropic.com nvidia.com science.org technologyreview.com ourworldindata.org climateconnections.org climatechange.ai eartharxiv.org", "AI OR artificial intelligence", "US"),
    ]:
        lang, code = ("zh-CN", "zh-Hans") if region == "CN" else ("en-US", "en")
        domains = " OR ".join("site:" + site for site in sites.split())
        query = quote(f"({terms}) ({domains}) when:4d")
        yield name, f"https://news.google.com/rss/search?q={query}&hl={lang}&gl={region}&ceid={region}:{code}"


def classify(title, abstract):
    if re.search("实训营|研讨会召开|论坛举办|入选.*案例|招聘|报名|招标|会议通知", title):
        return None
    if re.search(r"人工智能|智能体|大模型|机器学习|算力|数据中心|\b(?:AI|LLM|ChatGPT|Claude|Codex|Gemini)\b", title, re.I):
        for terms, topic, score in [
            ("气候|能源|气象|减排|电力|碳排放|风电|光伏|遥感|用电|水耗|能耗|电网", 0, 4),
            ("就业|经济|生产率|治理|收入|教育|劳动力|不平等", 2, 2),
            ("科研工具|教程|文献|学术写作|科研绘图|数据分析|工作流|workflow|data analysis|literature review|tutorial", 3, 1),
            ("科学发现|科学研究|科研|科学智能", 1, 1),
            ("自主研究|deep research|scientific reasoning", 4, 1),
        ]:
            if re.search(terms, title, re.I):
                return score, TOPICS[topic]
    match = application(title, abstract[:1500])
    if match:
        return {9: (4, TOPICS[0]), 7: (3, TOPICS[0]), 5: (2, TOPICS[2]), 3: (1, TOPICS[1])}[match[1]]


def read(path):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else []


def update(path, day, log):
    archive = read(path)
    since = (date.fromisoformat(day) - timedelta(days=3)).isoformat()

    def fetch(source):
        name, url = source
        try:
            _, raw = http_request(url, timeout=15, retries=1)
            return parse_feed(raw, {"name": name})
        except Exception as exc:
            log.warning("AI观察 %s: %s", name, exc)
            return []

    def key(title):
        return re.sub(r"\W", "", title.casefold())

    seen = {key(a["title"]) for a in archive}
    urls = {a["url"] for a in archive}
    candidates = []
    with ThreadPoolExecutor(5) as pool:
        for items in pool.map(fetch, feeds()):
            for item in items:
                if not since <= item.date <= day or not item.url.startswith(("https://", "http://")):
                    continue
                if urlsplit(item.url).hostname == "news.google.com":
                    title, sep, source = item.title.rpartition(" - ")
                    if sep:
                        item.title, item.journal = title, source
                    item.abstract = ""
                if key(item.title) in seen or item.url in urls:
                    continue
                match = classify(item.title, item.abstract)
                if match:
                    candidates.append((*match, item))
                    seen.add(key(item.title))
                    urls.add(item.url)
    candidates.sort(key=lambda row: (row[0], row[2].date), reverse=True)
    new = []
    for score, topic, item in candidates:
        focus = score >= 3
        tier = "must_read" if focus else "worth_reading"
        if sum(a["reportDate"] == day and a["tier"] == tier for a in archive + new) >= (3 if focus else 5):
            continue
        new.append(dict(title=item.title, journal=item.journal, jabbr=item.journal,
                        abstract=item.abstract[:900], url=item.url, pubdate=item.date,
                        authors=item.authors, doi="", reportDate=day, topic=topic, topics=[topic],
                        tier=tier, tierLabel="重点关注" if focus else "值得了解",
                        score=score, tkey="other"))
    if new:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(new + archive, ensure_ascii=False, indent=2), encoding="utf8")
    log.info("AI观察新增 %d 条", len(new))
    return new


def render(path, rows, translations, generated):
    for i, row in enumerate(rows):
        row["id"] = i
        tr = translations.get(row["url"].lower(), {})
        row.update(titleZh=tr.get("title", ""), abstractZh=tr.get("abstract", ""))
    page = build_html(rows, sorted({r["reportDate"] for r in rows}), TOPICS,
                      project="个人文献中心", generated_at=generated, observe=True)
    path.write_text(page, encoding="utf8", newline="\n")


def digest(title, body, rows, limit):
    if not rows:
        return title, body
    link = "https://manyanjiang.github.io/Journal-learning/ai.html"
    section = f"\n\n### [AI观察 · 新增 {len(rows)} 条]({link})"
    for row in rows:
        name = re.sub(r"[\[\]\r\n]", " ", row["title"])[:85]
        line = f"\n\n· {row['topic']}｜{name}"
        if len(section + line) > limit // 2:
            break
        section += line
    while len(body + section) > limit and "\n\n" in body:
        body = body.rsplit("\n\n", 1)[0]
    return title + f" · AI观察 {len(rows)} 条", body[:max(0, limit-len(section))] + section[:limit]
