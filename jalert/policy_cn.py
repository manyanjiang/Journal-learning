"""Collect national and provincial policy texts from official publication catalogues."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin, urlsplit

FILE = Path(__file__).resolve().parents[1] / "state/policy_cn.json"
ROOT = "https://new.tzxm.gov.cn/zckd/"
SECTIONS = ["fzgh", "cyzc", "flfg", "gfxwj", "jdhy"]
SEEDS = [
    "https://www.nea.gov.cn/20260625/0ccfdc1674e84868b49480edf584eb5f/c.html",
    "https://www.ndrc.gov.cn/xxgk/zcfb/tz/202311/t20231110_1361897.html",
    "https://www.gov.cn/zhengce/zhengceku/2021-10/26/content_5644984.htm",
    "https://www.mee.gov.cn/zcwj/gwywj/202610/t20261010_1175967.shtml",
]
ENERGY = re.compile(
    r"能源|电力|电网|煤电|煤炭|油气|天然气|石油|风电|光伏|太阳能|水电|核电|核能|"
    r"储能|氢能|绿氢|CCUS|碳捕集|碳市场|碳达峰|碳中和|碳排放|气候|新能源|"
    r"可再生能源|绿电|电价|绿证|抽水蓄能|算力|数据中心|东数西算|新型电力系统"
)
OVERALL_PLAN = re.compile(r"国民经济和社会发展第(十四|十五)个五年规划")
NOISE = re.compile(r"推进会|调度会|目标任务基本完成|召开")
DOC_NO = re.compile(r"[\u4e00-\u9fff]{1,12}〔\d{4}〕\d+号|(?:中华人民共和国)?国务院令第\d+号")
SIGNATURE_DATE = re.compile(r"\d{4}年\s*\d{1,2}月\s*\d{1,2}日")
AGENCY = re.compile(r"[\u4e00-\u9fff]{2,35}(?:委员会|政府|办公厅|办公室|改革委|监会|总局|银行|部|局|厅|署|院)")
ATTACHMENT = re.compile(r"^附件(?:\d+)?\s*[:：]|\.(?:pdf|docx?|xlsx?|zip|ofd|wps)$", re.I)
EFFECTIVE_DATE = re.compile(r"(?:本通知|本办法|本条例|本规定|本细则|本政策措施)自\s*(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日(?:起)?(?:实施|施行|执行)")
PROVINCES = "北京 天津 上海 重庆 河北 山西 辽宁 吉林 黑龙江 江苏 浙江 安徽 福建 江西 山东 河南 湖北 湖南 广东 海南 四川 贵州 云南 陕西 甘肃 青海 内蒙古 广西 西藏 宁夏 新疆".split()
RULES = {
    "顶层设计与战略规划":"新型能源体系|能源发展.?十五五|能源发展.?十四五|现代能源体系|国民经济和社会发展第(十四|十五)个五年规划",
    "碳达峰与碳中和":"碳达峰|碳中和|碳排放双控",
    "能源转型与能源安全":"能源转型|新型能源体系|能源发展|能源安全|能源保供",
    "气候变化与公正转型":"气候变化|气候适应|公正转型|能源贫困",
    "煤炭与煤电":"煤炭|煤电|燃煤",
    "石油与天然气":"石油|油气|天然气|煤层气|甲烷",
    "风能与太阳能":"风电|风能|光伏|太阳能|风光大基地",
    "水电及其他可再生能源":"水电|水力发电|地热|生物质|海洋能|可再生能源",
    "核能与核电":"核能|核电|核反应堆",
    "储能与系统灵活性":"储能|抽水蓄能|需求响应|系统灵活性",
    "氢能与新型燃料":"氢能|绿氢|氢气|绿色甲醇|绿色燃料|绿氨|可持续航空燃料",
    "CCUS 与碳移除":"CCUS|CCS|碳捕集|碳封存|碳移除|碳汇",
    "电力系统与电力市场":"电力|电网|电厂|输电|发电|配电",
    "电价与可再生能源支持机制":"电价|绿证|机制电量|上网电量",
    "碳市场与碳定价":"碳市场|碳排放权|碳定价|自愿减排|CCER",
    "财税激励与绿色金融":"绿色金融|绿色信贷|绿色债券|转型金融|碳减排支持工具",
    "能源空间布局与基础设施":"能源基地|输电通道|能源基础设施|能源走廊|管网",
    "AI、算力与能源":"算电|绿色算力|绿色数据中心|东数西算",
}


def fetch(url):
    proc = subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                           "--connect-timeout", "5", "--max-time", "15", "--retry", "1",
                           "--retry-max-time", "18", url], capture_output=True, timeout=38)
    if proc.returncode:
        raise ValueError(f"HTTP transport failure {proc.returncode}")
    return proc.stdout.decode("utf-8", errors="replace")


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta, self.parts, self.links = {}, [], []
        self.root, self.depth, self.ignored = "", 0, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.ignored or (self.depth and tag in ("figure", "figcaption", "nav", "footer", "script", "style", "aside")):
            if tag not in ("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"):
                self.ignored.append(tag)
            return
        if tag == "meta":
            self.meta[a.get("name","").lower()] = a.get("content","")
        if not self.depth and ("TRS_Editor" in a.get("class","") or a.get("id")=="detailContent"):
            self.root, self.depth = tag, 1
        elif self.depth and tag == self.root:
            self.depth += 1
        if self.depth and tag in ("p","div","li","tr","br"):
            self.parts.append("\n")
        if self.depth and tag == "td":
            self.parts.append(" ")
        if self.depth and tag=="a" and a.get("href"):
            self.links.append([a["href"],len(self.parts),None])

    def handle_endtag(self, tag):
        if self.ignored:
            if tag in self.ignored:
                del self.ignored[len(self.ignored)-1-self.ignored[::-1].index(tag):]
            return
        if self.depth and tag=="a" and self.links:
            self.links[-1][2]=len(self.parts)
        if self.depth and tag==self.root:
            self.depth-=1

    def handle_data(self, text):
        if self.depth and not self.ignored:
            self.parts.append(text)


def official_fields(title, body, metadata):
    lines = body.splitlines()
    number = next((m.group() for value in (metadata.get("docnumber", ""), metadata.get("filenumber", ""),
                   metadata.get("contentsource", ""), title) if (m := DOC_NO.search(value))), "")
    if not number:
        number = next((line for line in lines[:5] if DOC_NO.fullmatch(line)), "")
    for i, line in enumerate(lines):
        if not SIGNATURE_DATE.fullmatch(line):
            continue
        agencies = []
        for signature in reversed(lines[:i]):
            parts = re.split(r"[、 ]+(?=[\u4e00-\u9fff]{2})", signature)
            parts = ["".join(part.split()) for part in parts]
            if not all(AGENCY.fullmatch(part) for part in parts):
                break
            agencies[:0] = parts
        if agencies:
            return "、".join(agencies), number
    if "国务院令第" in number:
        return "国务院", number
    heading = title.partition("关于")[0].strip() if "关于" in title else ""
    for source in (metadata.get("authororganization", ""), heading, metadata.get("contentsource", "")):
        parts = re.split(r"[、\s]+", source.strip())
        if all(part == "国务院" or AGENCY.fullmatch(part) for part in parts):
            return "、".join(parts), number
    return "", number


def body_summary(body):
    for line in body.splitlines():
        if (len(line) >= 22 and re.search(r"[。！？；]", line) and not line.endswith(("：", ":"))
                and not ATTACHMENT.search(line) and not line.startswith(("图：", "图片", "图为", "责任编辑", "相关阅读"))
                and not line.startswith(("(", "（"))):
            if len(line) <= 220:
                return line
            sentences = list(re.finditer(r"[。！？；]", line[:220]))
            return line[:sentences[-1].end()] if sentences and sentences[-1].end() >= 22 else line[:219].rstrip() + "…"
    return ""


def effective_date(body):
    match = EFFECTIVE_DATE.search(body)
    if match:
        try:
            return date(*map(int, match.groups())).isoformat()
        except ValueError:
            pass
    return ""


def tags(title):
    found=[k for k,v in RULES.items() if re.search(v,title,re.I)]
    if ENERGY.search(title) and "顶层设计与战略规划" not in found and re.search(r"十五五|十四五|五年规划", title):
        found.insert(0,"顶层设计与战略规划")
    return found


def keep(title):
    if NOISE.search(title):
        return False
    if OVERALL_PLAN.search(title) and not ENERGY.search(title):
        return False
    return bool(ENERGY.search(title) or tags(title))


def record(url):
    doc=Document()
    doc.feed(fetch(url))
    title=doc.meta.get("articletitle","").strip()
    when=(doc.meta.get("pubdate") or doc.meta.get("publishdate",""))[:10]
    if not title or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",when):
        raise ValueError("missing official title or date")
    if when<"2021" or not keep(title):
        return None
    body="\n".join(" ".join(line.split()) for line in "".join(doc.parts).splitlines() if line.strip())
    summary=body_summary(body)
    issuer,doc_no=official_fields(title, body, doc.meta)
    attach=[]
    for href,start,end in doc.links:
        link=urljoin(url,href)
        if re.search(r"\.(pdf|docx?|xlsx?|zip|ofd|wps)(\?|$)",link,re.I) and urlsplit(link).scheme in ("http","https"):
            attach.append(dict(url=link,title="".join(doc.parts[start:end]).strip() if end else "附件"))
    if not body and not attach:
        raise ValueError("no official text or attachment")
    region=next((p for p in PROVINCES if p in title[:16] or p in issuer),"中央")
    kind=("征求意见稿" if "征求意见" in title else "官方解读" if "/jdhy/" in url or "解读" in title else "政策原文")
    return dict(area="国内",region=region,issuer=issuer,topics=tags(title),tool=next((v for k,v in [
        ("容量电价","容量电价"),("电价","电价机制"),("补贴","财政补贴"),("规划","规划目标"),("交易","市场交易"),("税","税收政策")] if k in title),""),
        kind=kind,status=("征求意见稿" if kind=="征求意见稿" else "已发布"),
        date=when,effective_date=effective_date(body),title=title,summary=summary,summary_source=url if summary else "",
        url=url,attachments=attach,body=body,doc_no=doc_no)


def catalogue(section,pages):
    links=[]
    for n in range(pages):
        url=f"{ROOT}{section}/"+(f"index_{n}.shtml" if n else "")
        try:
            html=fetch(url)
            hits=re.findall(r'<a\s+href="(\./(\d{6})/t[^"]+\.shtml)"[^>]*title="([^"]+)"',html)
            if not hits:
                print(section,n,"no official entries",flush=True)
                if n == 0:
                    return None
                break
            links.extend(urljoin(url,href) for href,month,t in hits if month>="202101" and keep(unescape(t)))
            if min(m for _,m,_ in hits)<"202101":
                break
        except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
            print(section,n,exc,flush=True)
            if n == 0:
                return None
            break
    print(section,"matched links",len(links),flush=True)
    return links


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--pages",type=int,default=1,help="catalogue pages per section; increase for historical recovery")
    ap.add_argument("--new-only", action="store_true", help="append new documents without replacing existing records")
    args=ap.parse_args()
    existing={r["url"]:r for r in json.loads(FILE.read_text(encoding="utf8"))
              if args.new_only or keep(r.get("title",""))} if FILE.exists() else {}
    initial_count = len(existing)
    with ThreadPoolExecutor(5) as pool:
        links=set(SEEDS)
        catalogues = list(pool.map(lambda s:catalogue(s,args.pages),SECTIONS))
        for group in catalogues:
            links.update(group or [])
    if args.new_only:
        links.difference_update(existing)
    seen_numbers = {r["doc_no"] for r in existing.values() if r.get("doc_no")}
    def get(url):
        try:
            return record(url)
        except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
            print("unavailable",url,exc,flush=True)
    with ThreadPoolExecutor(8) as pool:
        for row in pool.map(get,sorted(links)):
            if row:
                if args.new_only and row["doc_no"] in seen_numbers:
                    continue
                if row["doc_no"]:
                    seen_numbers.add(row["doc_no"])
                previous=existing.get(row["url"], {})
                for key in ("issuer", "doc_no", "summary", "summary_source", "effective_date"):
                    if previous.get(key) and (previous.get("field_reviewed") or not row[key]):
                        row[key]=previous[key]
                existing[row["url"]]={**previous, **row}
    added = len(existing) - initial_count
    if not existing or (not added and all(group is None for group in catalogues)):
        raise SystemExit("No domestic policy records available")
    if args.new_only and not added:
        print("Domestic policies: no new documents", flush=True)
        return
    rows=sorted(existing.values(),key=lambda r:(r["date"],r["title"]),reverse=True)
    tmp=FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    tmp.replace(FILE)
    print("Saved",len(rows),"domestic records;",added,"new",flush=True)

if __name__=="__main__":
    main()
