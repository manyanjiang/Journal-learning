import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from jalert import policy_cn, policy_intl, policy_render


class DomesticPolicyTests(unittest.TestCase):
    def test_summary_and_document_metadata_come_from_different_fields(self):
        html = """
        <meta name="ArticleTitle" content="关于印发能源规划的通知">
        <meta name="PubDate" content="2026-06-25">
        <meta name="ContentSource" content="发改能源〔2026〕884号">
        <div class="TRS_Editor">
          <figure><img alt="不能将这段足够长的配图说明提取为文件正文摘要。"></figure>
          <p>各省、自治区、直辖市人民政府，各有关部门、直属机构，有关企业：</p>
          <p>为推进能源系统转型，两部门研究制定了能源规划，并明确重点实施任务。</p>
          <p>本通知自2026年7月1日起实施。</p>
          <p>国家发展改革委</p><p>国 家 能 源 局</p><p>2026年6月13日</p>
        </div>
        """
        url = "https://www.ndrc.gov.cn/example.html"
        with patch.object(policy_cn, "fetch", return_value=html):
            row = policy_cn.record(url)
        self.assertEqual(row["issuer"], "国家发展改革委、国家能源局")
        self.assertEqual(row["doc_no"], "发改能源〔2026〕884号")
        self.assertEqual(row["date"], "2026-06-25")
        self.assertEqual(row["effective_date"], "2026-07-01")
        self.assertTrue(row["summary"].startswith("为推进能源系统转型"))
        self.assertEqual(row["summary_source"], url)
        self.assertNotIn("配图", row["body"])

    def test_attachment_only_document_has_no_automatic_summary(self):
        self.assertEqual(policy_cn.body_summary("附件：某项能源规划.pdf\n能源规划.ofd"), "")
        issuer, number = policy_cn.official_fields(
            "关于加快能源发展的意见",
            "落实此前印发的意见（国发〔2025〕11号）提出的各项要求。",
            {"contentsource": "中国政府网"},
        )
        self.assertEqual((issuer, number), ("", ""))

    def test_daily_collection_keeps_reviewed_rows_and_skips_duplicate_numbers(self):
        existing = {"url": "https://www.ndrc.gov.cn/old", "title": "原有能源文件", "date": "2025-01-01",
                    "doc_no": "发改能源〔2025〕123号", "summary": "已核验摘要"}
        duplicate = {**existing, "url": "https://www.nea.gov.cn/duplicate", "summary": "自动抓取摘要"}
        new = {**existing, "url": "https://www.nea.gov.cn/new", "doc_no": "发改能源〔2025〕124号"}
        source = {r["url"]: r for r in (duplicate, new)}
        with TemporaryDirectory() as directory:
            target = Path(directory) / "policy_cn.json"
            target.write_text(json.dumps([existing]), encoding="utf-8")
            with (patch.object(policy_cn, "FILE", target), patch.object(policy_cn, "SEEDS", []),
                  patch.object(policy_cn, "catalogue", return_value=[existing["url"], *source]),
                  patch.object(policy_cn, "record", side_effect=source.__getitem__) as collect,
                  patch("sys.argv", ["policy_cn", "--new-only"])):
                policy_cn.main()
            self.assertCountEqual(json.loads(target.read_text(encoding="utf-8")), [existing, new])
            self.assertEqual(collect.call_count, 2)


class InternationalPolicyTests(unittest.TestCase):
    def test_uk_search_uses_exact_phrase_and_skips_existing_urls(self):
        known = "https://www.gov.uk/government/publications/capacity-market"
        results = {"results": [{"title": "Capacity Market", "format": "policy_paper",
                                "link": urlsplit(known).path}]}
        with patch.object(policy_intl, "get", return_value=json.dumps(results)) as get:
            self.assertEqual(policy_intl.uk(("capacity market", policy_intl.SYSTEM, "容量市场"), {known}), [])
        get.assert_called_once()
        query = parse_qs(urlsplit(get.call_args.args[0]).query)
        self.assertEqual(query["q"], ['"capacity market"'])
        self.assertEqual(query["order"], ["-public_timestamp"])

    def test_ignores_captions_and_related_links_but_keeps_official_attachments(self):
        row = policy_intl.record("韩国", "", "核能", "规划", "官方报道", "电力规划",
                                 "https://www.korea.net/policy")
        html = """
        <main>
          <div class="image-caption"><p>This lengthy caption describes a photograph of an existing nuclear generating station.</p></div>
          <p>The ministry stated that site evaluation would begin before construction permits were issued.</p>
          <div class="related-links"><p>Other government releases can be found at the following links elsewhere on this website.</p></div>
          <p><a href="/plan.pdf">Official implementation plan</a></p>
        </main>
        """
        policy_intl.extract(row, html)
        self.assertTrue(row["summary"].startswith("The ministry stated"))
        self.assertEqual(row["summary_source"], row["url"])
        self.assertEqual(len(row["paragraphs"]), 1)
        self.assertEqual(row["attachments"][0]["url"], "https://www.korea.net/plan.pdf")


class HistoryEligibilityTests(unittest.TestCase):
    def test_only_operating_and_legacy_obligation_records_with_evidence_qualify(self):
        row = {"area": "国际", "kind": "官方指南", "status": "实施中", "history": ["已开始执行"],
               "verified": "2025-01-01", "evidence_note": "监管机构列出现行义务",
               "evidence": "https://www.ofgem.gov.uk/guidance/obligations"}
        self.assertTrue(policy_render.history_eligible(row))
        self.assertTrue(policy_render.history_eligible({**row, "status": "存量履约"}))
        for patch_values in (
            {"status": "征求意见"}, {"status": "已发布"}, {"status": "已被替代"}, {"status": "尚未生效"},
            {"kind": "征求意见稿"}, {"kind": "官方报道"}, {"area": "国内"}, {"evidence_note": ""},
            {"verified": "2099-01-01"}, {"verified": "2025-02-30"},
            {"evidence": "https://ofgem.gov.uk.example.org/guidance"}, {"evidence": "https://www.ofgem.gov.uk/"},
        ):
            with self.subTest(patch_values=patch_values):
                self.assertFalse(policy_render.history_eligible({**row, **patch_values}))


if __name__ == "__main__":
    unittest.main()
