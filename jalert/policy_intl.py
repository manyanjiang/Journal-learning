"""Fetch official international energy policy documents; retain each successful URL."""
import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

OUT = Path(__file__).resolve().parents[1] / "state/policy_intl.json"
CARBON = "碳市场与碳定价"
POWER = "电价与可再生能源支持机制"
SYSTEM = "电力系统与电力市场"
CCUS = "CCUS与碳移除"
FISCAL = "财税激励与绿色金融"
PLAN = "顶层设计与战略规划"
H2 = "氢能与新型燃料"
UK = "https://www.gov.uk"
FR = "https://www.federalregister.gov/api/v1/documents"
# Official policy pages are revisited to collect attachment and text changes.
SEEDS = [
 ("欧盟","欧盟委员会",CARBON,"碳边境调节","官方指南","欧盟碳边境调节机制（CBAM）","https://taxation-customs.ec.europa.eu/carbon-border-adjustment-mechanism_en"),
 ("日本","经济产业省资源能源厅",PLAN,"国家能源规划","正式文件","日本战略能源计划：历次规划与第七次规划正文","https://www.enecho.meti.go.jp/en/category/others/basic_plan/"),
 ("加拿大","加拿大政府",SYSTEM,"排放标准","官方解读","加拿大清洁电力法规与清洁电力转型","https://www.canada.ca/en/services/environment/weather/climatechange/climate-plan/clean-electricity.html"),
 ("澳大利亚","DCCEEW",SYSTEM,"收入保障","执行文件","容量投资计划：项目和招标进展","https://www.dcceew.gov.au/energy/renewable/capacity-investment-scheme/progress-projects-tenders"),
 ("德国","",POWER,"可再生能源支持","正式文件","德国可再生能源法（EEG）合并文本","https://www.gesetze-im-internet.de/eeg_2014/BJNR106610014.html"),
 ("法国","法国生态转型主管部门",PLAN,"能源规划","正式文件","法国能源多年期规划（PPE）及附件","https://www.ecologie.gouv.fr/politiques-publiques/programmations-pluriannuelles-lenergie-ppe"),
 ("印度","新能源和可再生能源部",H2,"国家产业计划","官方指南","印度国家绿色氢能任务","https://nghm.mnre.gov.in/overviews?language=en"),
 ("韩国","韩国文化体育观光部（Korea.net）","核能与核电","电力规划","官方报道","韩国第十一次电力供需基本计划：两座核电站建设安排","https://www.korea.net/NewsFocus/policies/view?articleId=286433&koreanId=286406","2026-01-27"),
 ("美国","美国国税局",CCUS,"税收抵免","官方指南","碳氧化物封存税收抵免（45Q）","https://www.irs.gov/credits-deductions/credit-for-carbon-oxide-sequestration"),
]
UK_TERMS = [
 ("contracts for difference",POWER,"差价合约"),("capacity market",SYSTEM,"容量市场"),
 ("renewables obligation",POWER,"可再生能源义务"),
 ("feed-in tariffs",POWER,"固定上网电价"),("smart export guarantee",POWER,"余电收购"),
 ("regulated asset base","核能与核电","受监管资产基础"),
 ("UK emissions trading",CARBON,"排放交易"),
]
US_TERMS = [
 ("carbon oxide sequestration",CCUS),("clean hydrogen production credit",H2),
 ("clean electricity investment credit",FISCAL),("clean electricity production credit",FISCAL),
]

def get(url):
    req = Request(url, headers={"User-Agent":"CEPE-tracker/1.0 (public policy research)"})
    with urlopen(req,timeout=12) as r:
        if r.status != 200:
            raise ValueError(f"HTTP {r.status}")
        raw = r.read(8_000_000)
        if not raw: raise ValueError("empty document")
        return raw.decode(r.headers.get_content_charset() or "utf-8", errors="replace")


def text(value):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", value or "")).split())


def record(region,issuer,topic,tool,kind,title,url,stamp="",summary=""):
    summary = text(summary)
    return dict(area="国际",region=region,issuer=issuer,topics=[topic],tool=tool,kind=kind,
                status="征求意见" if kind=="征求意见稿" else "已发布",
                date=stamp,title=title,summary=summary,summary_source=url if summary else "",
                url=url,attachments=[])


class Prose(HTMLParser):
    excluded_tags = {"figure", "figcaption", "aside", "nav", "footer", "header", "script", "style", "noscript"}
    void_tags = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    excluded_classes = re.compile(r"caption|(?:photo|image)[-_ ]credit|breadcrumb|related[-_ ]|cookie|attachments?", re.I)

    def __init__(self):
        super().__init__()
        self.ignored = []
        self.paragraphs = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        label = " ".join(attrs.get(key) or "" for key in ("class", "id"))
        if self.ignored or tag in self.excluded_tags or self.excluded_classes.search(label):
            if tag not in self.void_tags:
                self.ignored.append(tag)
            return
        if tag == "p":
            self.handle_endtag("p")
            self.current = []
        elif tag == "br" and self.current is not None:
            self.current.append(" ")

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
            return
        if tag == "p" and self.current is not None:
            self.paragraphs.append(" ".join("".join(self.current).split()))
            self.current = None

    def handle_data(self, data):
        if not self.ignored and self.current is not None:
            self.current.append(data)


def extract(row, html):
    html = re.sub(r"<(script|style|nav|footer|header)\b[^>]*>.*?</\1>", "", html, flags=re.I|re.S)
    main = re.search(r"<main\b[^>]*>(.*?)</main>",html,re.I|re.S)
    fragment = main[1] if main else html
    prose = Prose()
    prose.feed(fragment)
    prose.close()
    prose.handle_endtag("p")
    pars = [p for p in prose.paragraphs if len(p)>65 and not re.search(
        r"cookie|javascript|browser does not|skip to|your feedback|\bshown (?:are|is)\b|^(?:photo|image)[: ]|\.(?:pdf|docx?|xlsx?)$", p, re.I)]
    if pars:
        row["paragraphs"]=list(dict.fromkeys(pars))[:8]
        if not row["summary"]:
            row["summary"]=pars[0][:650]
            row["summary_source"]=row["url"]
    for href, label in re.findall(r'<a\b[^>]*?href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',fragment,re.I|re.S):
        url=urljoin(row["url"],unescape(href)); path=urlsplit(url).path
        if url.startswith(("http://","https://")) and re.search(r"\.(pdf|docx?|xlsx?|csv)$",path,re.I):
            attach={"title":text(label) or path.rsplit("/",1)[-1],"url":url}
            if not any(a["url"]==url for a in row["attachments"]):row["attachments"].append(attach)
    return row


def seeded(args):
    row=record(*args)
    html=get(row["url"])
    if "access denied" in html[:300].lower() or "just a moment" in html[:500].lower():
        raise ValueError("source blocked")
    extract(row,html)
    return [row]


def uk(args, known=()):
    term,topic,tool=args
    query=urlencode(dict(q=f'"{term}"',count=40,order="-public_timestamp",fields="title,link,format,public_timestamp,description,organisations"))
    results=json.loads(get(UK+"/api/search.json?"+query))["results"]
    rows=[]
    for x in results:
        title=x["title"];fmt=x.get("format","")
        if not any(k in title.lower() for k in [term.lower(),{"contracts for difference":"cfd","uk emissions trading":"uk ets","feed-in tariffs":"feed-in tariff"}.get(term.lower(),term.lower())]):continue
        consultations = {"consultation", "open_consultation", "closed_consultation"}
        if fmt not in consultations | {"guidance","detailed_guide","publication","consultation_outcome","policy_paper","statutory_guidance","regulation"}:continue
        url=urljoin(UK,x["link"])
        if url in known:
            continue
        try:
            d=json.loads(get(UK+"/api/content"+urlsplit(url).path))
            details=d.get("details",{});stamp=(d.get("first_published_at") or x.get("public_timestamp") or "")[:10]
            if not stamp or stamp<"2015" or stamp>str(date.today()):continue
            kind="征求意见稿" if fmt in consultations or d.get("document_type") in consultations else "官方指南" if "guid" in d.get("document_type","") else "执行文件"
            row=record("英国","、".join(o["title"] for o in x.get("organisations",[]) if o.get("title")),topic,tool,kind,title,url,stamp,d.get("description") or x.get("description"))
            row["updated"]=(d.get("public_updated_at") or "")[:10]
            for a in details.get("attachments") or []:
                if str(a.get("url","")).startswith("https://"):row["attachments"].append({"title":a.get("title") or "官方附件","url":a["url"]})
            body=details.get("body","")
            if isinstance(body,str):extract(row,body)
            rows.append(row)
        except Exception as exc:print("UK document", url, str(exc)[:100],flush=True)
        if len(rows)>=6:break
    return rows


def us(args):
    term,topic=args
    query=urlencode([("conditions[term]",'"'+term+'"'),("conditions[type][]","RULE"),("conditions[type][]","PRORULE"),("conditions[publication_date][gte]","2015-01-01"),("per_page",50),("order","newest")])
    rows=[]
    for x in json.loads(get(FR+".json?"+query))["results"]:
        if not re.search(r"sequestration|clean hydrogen|clean electricity|energy credit",x["title"],re.I):continue
        if not any("revenue service" in a["name"].lower() or "treasury" in a["name"].lower() for a in x["agencies"]):continue
        row=record("美国","、".join(a["name"] for a in x["agencies"]),topic,"税收抵免","征求意见稿" if x["type"]=="Proposed Rule" else "正式文件",x["title"],x["html_url"],x["publication_date"],x["abstract"])
        row["doc_no"]=x["document_number"]
        if x["pdf_url"]:row["attachments"].append(dict(title="Federal Register 官方文件 PDF",url=x["pdf_url"]))
        rows.append(row)
        if len(rows)>=10:break
    return rows


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--new-only", action="store_true", help="append new documents without replacing existing records")
    args=ap.parse_args()
    rows={x["url"]:x for x in json.loads(OUT.read_text(encoding="utf8"))} if OUT.exists() else {}
    known = frozenset(rows) if args.new_only else frozenset()
    initial_count = len(rows)
    tasks=[(seeded,a) for a in SEEDS]+[(uk,a) for a in UK_TERMS]+[(us,a) for a in US_TERMS]
    def run(task):
        fn,args=task
        try:
            if fn is seeded and args[6] in known:
                return []
            result = fn(args, known) if fn is uk else fn(args)
            print(fn.__name__, args[0], len(result), flush=True)
            return result
        except Exception as exc:
            print("FAILED", fn.__name__, args[0], str(exc)[:100], file=sys.stderr, flush=True)
            return None
    searchable = 0
    with ThreadPoolExecutor(10) as pool:
        for (fn, _), group in zip(tasks, pool.map(run,tasks)):
            if group is None:
                continue
            if fn in (uk, us):
                searchable += 1
            for row in group:
                if row["url"] in known:
                    continue
                if row["url"] in rows:
                    previous = rows[row["url"]]
                    row["topics"]=list(dict.fromkeys(previous["topics"]+row["topics"]))
                    for key in ("issuer", "summary", "summary_source", "date"):
                        if previous.get(key) and (previous.get("field_reviewed") or not row[key]):
                            row[key]=previous[key]
                    row={**previous, **row}
                rows[row["url"]]=row
    added = len(rows) - initial_count
    if not searchable and not added:
        raise SystemExit("No international policy search sources available")
    if rows and (not args.new_only or added):
        tmp=OUT.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(rows.values(),key=lambda x:(x["date"],x["title"]),reverse=True),ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        tmp.replace(OUT)
    print("International documents:",len(rows),";",added,"new")

if __name__=="__main__":main()
