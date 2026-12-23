"""Build the renamed CEPE tracker preview pages without touching the live site."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from jalert.cards import write_cards  # noqa: E402
from jalert.config import load_config  # noqa: E402
from jalert import observe  # noqa: E402
from jalert.policy_render import load_rows, render  # noqa: E402

CN = ROOT / "state/policy_cn.json"
INTL_CURATED = [
    {
        "area": "国际",
        "region": "日本",
        "issuer": "经济产业省资源能源厅",
        "topics": ["顶层设计与战略规划", "能源转型与能源安全"],
        "tool": "国家能源规划",
        "kind": "正式文件",
        "status": "已发布",
        "date": "2025-02-18",
        "title": "日本第七次战略能源计划",
        "summary": "资源能源厅公布第七次战略能源计划全文、概要及2040财年能源供需展望。内阁决定新闻稿日期为2025年2月18日。",
        "url": "https://www.enecho.meti.go.jp/en/category/others/basic_plan/",
        "attachments": [
            {"title": "The 7th Strategic Energy Plan (Full Text)", "url": "https://www.enecho.meti.go.jp/category/others/basic_plan/pdf/2025_strategic_energy_plan.pdf"},
            {"title": "The 7th Strategic Energy Plan (Outline)", "url": "https://www.enecho.meti.go.jp/en/category/others/basic_plan/pdf/7th_outline.pdf"},
        ],
    },
    {
        "area": "国际",
        "region": "法国",
        "issuer": "法国生态转型主管部门",
        "topics": ["顶层设计与战略规划", "能源转型与能源安全"],
        "tool": "国家能源规划",
        "kind": "正式文件",
        "status": "已发布",
        "date": "2026-02-13",
        "title": "法国第三份能源多年期规划（PPE3）",
        "summary": "法国政府于2026年2月13日发布PPE3，作为2026—2035年能源战略，并衔接2050年碳中和路径。该页同时提供2019—2028年PPE文本及已失效的2016—2023年PPE。",
        "url": "https://www.ecologie.gouv.fr/politiques-publiques/programmations-pluriannuelles-lenergie-ppe",
        "attachments": [],
    },
    {
        "area": "国际",
        "region": "加拿大",
        "issuer": "加拿大环境与气候变化部",
        "topics": ["电力系统与电力市场", "能源转型与能源安全"],
        "tool": "排放标准",
        "kind": "正式文件",
        "status": "已发布",
        "date": "2024-12",
        "title": "加拿大清洁电力法规（Clean Electricity Regulations）",
        "summary": "法规于2024年12月最终确定。自2035年起，对几乎所有使用化石燃料、装机不低于25兆瓦且接入北美可靠性标准电网的发电机组设定二氧化碳排放限值，目标是到2050年实现净零电力系统。",
        "url": "https://www.canada.ca/en/services/environment/weather/climatechange/climate-plan/clean-electricity.html",
        "attachments": [],
    },
    {
        "area": "国际",
        "region": "澳大利亚",
        "issuer": "DCCEEW",
        "topics": ["电价与可再生能源支持机制", "储能与系统灵活性"],
        "tool": "收入保障",
        "kind": "官方指南",
        "status": "实施中",
        "date": "2026-11-27",
        "title": "澳大利亚容量投资计划（Capacity Investment Scheme）",
        "summary": "联邦收入承保机制，支持可再生能源发电与可调度清洁容量。官方说明目标为2030年电网可再生能源电力占比82%，并在2030年前新增40吉瓦容量，其中发电26吉瓦、可调度容量14吉瓦。招标安排延续至2027年。",
        "url": "https://www.dcceew.gov.au/energy/renewable/capacity-investment-scheme",
        "attachments": [],
    },
]
CURATED = [
    {
        "area": "国内",
        "region": "中央",
        "issuer": "中共中央、国务院",
        "topics": ["碳达峰与碳中和", "顶层设计与战略规划", "能源转型与能源安全"],
        "tool": "规划目标",
        "kind": "政策原文",
        "status": "已发布",
        "date": "2021-10-24",
        "title": "中共中央 国务院关于完整准确全面贯彻新发展理念做好碳达峰碳中和工作的意见",
        "summary": "双碳工作顶层文件。提出到2030年非化石能源消费比重达到25%左右、风电太阳能总装机12亿千瓦以上，到2060年非化石能源消费比重达到80%以上。",
        "url": "https://www.gov.cn/zhengce/2021-10/24/content_5644613.htm",
        "attachments": [],
        "doc_no": "",
        "body": "",
    },
    {
        "area": "国内",
        "region": "中央",
        "issuer": "国务院",
        "topics": ["碳达峰与碳中和", "能源转型与能源安全", "煤炭与煤电"],
        "tool": "规划目标",
        "kind": "政策原文",
        "status": "已发布",
        "date": "2021-10-26",
        "title": "国务院关于印发2030年前碳达峰行动方案的通知",
        "summary": "部署能源绿色低碳转型等碳达峰十大行动，明确2025年、2030年非化石能源消费比重和单位GDP二氧化碳排放下降目标。",
        "url": "https://www.gov.cn/zhengce/zhengceku/2021-10/26/content_5644984.htm",
        "attachments": [],
        "doc_no": "国发〔2021〕23号",
        "body": "",
    },
]


def tidy_cn() -> None:
    rows = json.loads(CN.read_text(encoding="utf-8"))
    by_url = {row["url"]: row for row in rows}
    for row in CURATED:
        by_url[row["url"]] = {**by_url.get(row["url"], {}), **row}
    cleaned = []
    seen_titles = set()
    for row in sorted(by_url.values(), key=lambda r: (r.get("date") or "", r.get("title") or ""), reverse=True):
        title = re.sub(r"\s+", "", row.get("title") or "")
        title = title.replace("(发改能源〔2026〕884号)", "")
        if title in seen_titles:
            continue
        seen_titles.add(title)
        if "人工智能+" in (row.get("title") or "") and row.get("doc_no") == "国发〔2025〕11号":
            row["doc_no"] = ""
            row["topics"] = list(dict.fromkeys((row.get("topics") or []) + ["AI、算力与能源", "能源转型与能源安全"]))
            row["summary"] = "落实国务院“人工智能+”行动，推动人工智能与能源产业融合，并提出算力与电力协同发展要求。"
        if row.get("issuer") == "工信部联电子〔2025〕7号":
            row["issuer"] = "工业和信息化部等八部门"
            row["doc_no"] = "工信部联电子〔2025〕7号"
        if re.search(r"国民经济和社会发展第(十四|十五)个五年规划", row.get("title") or "") and not re.search(
            r"能源|电力|煤电|氢能|储能|碳达峰|碳中和", row.get("title") or ""
        ):
            continue
        if "东数西算" in (row.get("title") or "") and "解读之一" not in (row.get("title") or ""):
            continue
        row["topics"] = [t.replace("CCUS 与碳移除", "CCUS与碳移除") for t in (row.get("topics") or [])]
        cleaned.append(row)
    CN.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    intl_path = ROOT / "state/policy_intl.json"
    intl = json.loads(intl_path.read_text(encoding="utf-8"))
    by_url = {row["url"]: row for row in intl}
    for row in INTL_CURATED:
        by_url[row["url"]] = {**by_url.get(row["url"], {}), **row}
    intl = list(by_url.values())
    seen, unique = set(), []
    for row in intl:
        stamp = (row.get("title") or "", row.get("date") or "", row.get("kind") or "")
        if stamp in seen:
            continue
        seen.add(stamp)
        row["topics"] = [t.replace("CCUS 与碳移除", "CCUS与碳移除") for t in (row.get("topics") or [])]
        unique.append(row)
    intl_path.write_text(json.dumps(unique, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_reader() -> Path:
    cfg = load_config(str(ROOT / "config.json"))
    topic_labels = [k.get("label", "") for k in cfg.get("keywords", [])]
    journal_order = [j.get("name", "") for j in cfg.get("journals", []) if j.get("enabled", True)]
    observations = observe.read(ROOT / "state/ai-observe.json")
    out = ROOT / "docs/preview/index.html"
    written = write_cards(
        ROOT / "reports",
        out,
        project=cfg.get("project", {}).get("name", "CEPE tracker") + " · 设计预览",
        topic_labels=topic_labels,
        journal_order=journal_order,
        observations=observations,
        observation_topics=observe.TOPICS,
    )
    if written is None:
        raise SystemExit("no reports available for preview")
    html = written.read_text(encoding="utf-8")
    html = html.replace('href="policy/"', 'href="policy/"')
    written.write_text(html, encoding="utf-8", newline="\n")
    return written


def main() -> None:
    tidy_cn()
    policy = render(ROOT / "docs/preview/policy/index.html")
    reader = build_reader()
    print("preview reader", reader)
    print("preview policy", policy, "records", len(load_rows()))


if __name__ == "__main__":
    main()
