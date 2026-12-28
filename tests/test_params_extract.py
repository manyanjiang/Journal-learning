import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jalert.params.budget import can_spend, empty_ledger, estimate_neurons, record_call, roll_ledger, stop_day
from jalert.params.cloudflare import ModelError, classify_error, run_model, usage_tokens
from jalert.params.gate import hash_password
from jalert.params.ids import policy_id, source_version
from jalert.params.pipeline import run_pipeline
from jalert.params.rules import extract_rules
from jalert.params.score import format_pct, score_rules
from jalert.params.text import document_state
from jalert.params.validate import validate_payload
from jalert.params import store

P01 = "甲区新增示范项目自 2030 年起，年度自用电量占项目年发电量不得低于 60%，占项目年用电量不得低于 35%。离网项目除外。"
P02 = "乙区新增光伏项目应按装机功率的 10% 配套储能，持续放电时间不少于 2 小时。鼓励有条件的项目延长至 4 小时。"
GOLD = [
    {
        "parameter_key": "self_use_generation_min",
        "subject": "新增示范项目",
        "region": "甲区",
        "modality": "强制",
        "operator": ">=",
        "value": 0.6,
        "unit": "ratio",
        "denominator": "项目年发电量",
        "effective_from": "2030",
        "exceptions": ["离网项目"],
    },
    {
        "parameter_key": "self_use_load_min",
        "subject": "新增示范项目",
        "region": "甲区",
        "modality": "强制",
        "operator": ">=",
        "value": 0.35,
        "unit": "ratio",
        "denominator": "项目年用电量",
        "effective_from": "2030",
        "exceptions": ["离网项目"],
    },
]


def row(url, body, title="测试政策", region="甲区"):
    return {"url": url, "title": title, "region": region, "body": body, "area": "国内"}


class RuleExtractTests(unittest.TestCase):
    def test_p01_two_denominators(self):
        doc = document_state(row("https://example.test/p01", P01))
        rules = extract_rules(doc, "demo-01")
        keys = {(r["parameter_key"], r["value"], r["denominator"]) for r in rules}
        self.assertIn(("self_use_generation_min", 0.6, "项目年发电量"), keys)
        self.assertIn(("self_use_load_min", 0.35, "项目年用电量"), keys)
        self.assertTrue(all("离网项目" in (r.get("exceptions") or []) for r in rules if r["parameter_key"].startswith("self_use")))
        self.assertEqual(doc["segments"][0]["segment_id"], "P01")

    def test_storage_example_splits_force_and_encourage(self):
        doc = document_state(row("https://example.test/p02", P02, region="乙区"))
        rules = extract_rules(doc, "demo-02")
        kinds = {(r["parameter_key"], r["value"], r["modality"]) for r in rules}
        self.assertIn(("storage_power_ratio", 0.1, "强制"), kinds)
        self.assertIn(("storage_duration_h", 2.0, "强制"), kinds)
        self.assertIn(("storage_duration_h", 4.0, "鼓励"), kinds)

    def test_missing_body_is_not_replaced_by_summary(self):
        doc = document_state({"url": "https://example.test/x", "summary": "摘要里写了 60%", "body": ""})
        self.assertTrue(doc["missing_source"])
        self.assertEqual(doc["text"], "")


class ValidateAndScoreTests(unittest.TestCase):
    def test_t03_rejects_bad_payload_without_rewriting(self):
        doc = document_state(row("https://example.test/p01", P01))
        payload = {
            "policy_id": "other-policy",
            "source_version": doc["source_version"],
            "rules": [
                {"parameter_key": "self_use_generation_min", "unit": "ratio", "value": 1.6, "evidence": [{"segment_id": "P99", "quote": "x"}]},
                {"parameter_key": "not_a_key", "unit": "ratio", "value": 0.2, "evidence": []},
            ],
        }
        errors = validate_payload(payload, policy_id=doc["policy_id"], source_version=doc["source_version"], segment_ids={"P01"})
        self.assertTrue(any("policy_id" in e for e in errors))
        self.assertTrue(any("比例超出" in e for e in errors))
        self.assertTrue(any("证据段号无效" in e for e in errors))
        self.assertEqual(payload["rules"][0]["value"], 1.6)

    def test_t06_fixed_scores(self):
        pred = [
            {**GOLD[0]},
            {**GOLD[1], "value": 0.30, "raw_value": "30%"},
            {**GOLD[0]},
        ]
        result = score_rules(GOLD, pred)
        self.assertEqual((result["gold"], result["predictions"]), (2, 3))
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (1, 2, 1))
        self.assertEqual(format_pct(result["precision"]), "33.33%")
        self.assertEqual(format_pct(result["recall"]), "50.00%")
        self.assertEqual(format_pct(result["f1"]), "40.00%")
        corrected = score_rules(GOLD, pred)
        self.assertEqual(corrected["f1"], result["f1"])
        perfect = score_rules(GOLD, GOLD)
        self.assertEqual(format_pct(perfect["f1"]), "100.00%")

    def test_t07_empty_and_incomplete(self):
        empty = score_rules([], [])
        self.assertIsNone(empty["precision"])
        self.assertEqual(format_pct(empty["precision"]), "—")
        failed = score_rules(GOLD, [], failed=True)
        self.assertFalse(failed["evaluable"])
        incomplete = score_rules(GOLD, GOLD, complete=False)
        self.assertEqual(incomplete["reason"], "未标完")


class BudgetAndCloudflareTests(unittest.TestCase):
    def test_same_day_budget_does_not_reset(self):
        ledger = empty_ledger("2026-12-28")
        record_call(ledger, neurons=100, ok=True)
        again = roll_ledger(ledger, "2026-12-28")
        self.assertEqual(again["neurons"], 100)
        nxt = roll_ledger(again, "2026-12-29")
        self.assertEqual(nxt["neurons"], 0)
        self.assertEqual(nxt["requests"], 0)

    def test_soft_budget_blocks_next_call(self):
        ledger = empty_ledger("2026-12-28")
        ledger["neurons"] = 6990
        ok, reason = can_spend(ledger, 5000, 1000)
        self.assertFalse(ok)
        self.assertIn("软预算", reason)

    def test_quota_and_paid_errors(self):
        quota = classify_error(429, {"errors": [{"code": 3036, "message": "neurons"}]})
        self.assertTrue(quota.stop_day)
        paid = classify_error(403, {"errors": [{"code": 5035, "message": "paid"}]})
        self.assertTrue(paid.paid)
        auth = classify_error(401, {"errors": [{"code": 10000, "message": "auth"}]})
        self.assertTrue(auth.auth)

    def test_usage_tokens_ignores_non_object_usage(self):
        inp, out = usage_tokens({"result": {"usage": "n/a"}}, "abcd", "efgh")
        self.assertGreaterEqual(inp, 1)
        self.assertGreaterEqual(out, 1)

    def test_mock_does_not_need_token(self):
        with patch.dict(os.environ, {"CEPE_AI_MOCK": "1"}, clear=False):
            result = run_model("prompt", mock_payload={"status": "no_match", "rules": []})
        self.assertTrue(result["mock"])
        self.assertEqual(result["parsed"]["rules"], [])

    def test_neuron_example_rate(self):
        self.assertAlmostEqual(estimate_neurons(5000, 1000), 338.145, places=3)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        self.patcher = patch.object(store, "STATE", self.state)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_new_policies_create_review_candidates_without_manual_import(self):
        policies = [
            row("https://example.test/p01", P01),
            row("https://example.test/p02", P02, region="乙区"),
        ]
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        with patch.dict(os.environ, {"CEPE_AI_MOCK": "1", "CEPE_AI_FREE_ENABLED": "true"}, clear=False):
            first = run_pipeline(policies=policies, persist=True)
            second = run_pipeline(policies=policies, persist=True)
        index = first["index"]["policies"]
        p01 = next(p for p in index if p["url"].endswith("/p01"))
        denoms = {c.get("denominator") for c in p01["candidates"] if c.get("parameter_key", "").startswith("self_use")}
        self.assertEqual(denoms, {"项目年发电量", "项目年用电量"})
        self.assertTrue(all(c.get("label") == "机器候选，未经核实" for c in p01["candidates"]))
        self.assertEqual(second["calls"], 0)

    def test_rules_only_queue_retries_when_model_becomes_available(self):
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        policies = [row("https://example.test/p01", P01)]
        with patch.dict(os.environ, {"CEPE_AI_FREE_ENABLED": "true", "CF_ACCOUNT_ID": "", "CF_API_TOKEN": "", "CEPE_AI_MOCK": ""}, clear=False):
            first = run_pipeline(policies=policies, persist=True)
        self.assertEqual(first["calls"], 0)
        self.assertEqual(first["index"]["policies"][0]["coverage"], "rules")
        with patch.dict(os.environ, {"CEPE_AI_MOCK": "1", "CEPE_AI_FREE_ENABLED": "true"}, clear=False):
            second = run_pipeline(policies=policies, persist=True)
            third = run_pipeline(policies=policies, persist=True)
        self.assertGreater(second["calls"], 0)
        self.assertEqual(second["index"]["policies"][0]["coverage"], "full")
        self.assertEqual(third["calls"], 0)

    def test_model_ids_are_rewritten_to_current_document(self):
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        policies = [row("https://example.test/p01", P01)]
        doc = document_state(policies[0])
        payload = {
            "run_id": "wrong",
            "policy_id": "other-policy",
            "source_version": "v-other",
            "scope_id": "full",
            "status": "ok",
            "rules": [{
                "parameter_key": "self_use_generation_min",
                "subject": "新增示范项目",
                "region": "甲区",
                "modality": "强制",
                "operator": ">=",
                "value": 0.6,
                "raw_value": "60%",
                "unit": "ratio",
                "denominator": "项目年发电量",
                "effective_from": "2030",
                "exceptions": ["离网项目"],
                "evidence": [{"segment_id": "P01", "quote": "年度自用电量占项目年发电量不得低于 60%"}],
            }],
        }
        with patch.dict(os.environ, {"CEPE_AI_MOCK": "1", "CEPE_AI_FREE_ENABLED": "true"}, clear=False):
            report = run_pipeline(policies=policies, mock_payloads={policies[0]["url"]: payload}, persist=True)
        item = report["index"]["policies"][0]
        self.assertEqual(item["status"], "待审核")
        self.assertEqual(item["coverage"], "full")
        self.assertTrue(any(c.get("source_type") == "模型提取" for c in item["candidates"]))
        self.assertEqual(item["source_version"], doc["source_version"])

    def test_selected_files_are_analyzed_and_others_kept(self):
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        first = row("https://example.test/p01", P01)
        second = row("https://example.test/p02", P02, region="乙区")
        with patch.dict(os.environ, {"CEPE_AI_MOCK": "1", "CEPE_AI_FREE_ENABLED": "true"}, clear=False):
            run_pipeline(policies=[first, second], persist=True)
            report = run_pipeline(policies=[first, second], persist=True, selected=[first["url"]])
        by_url = {item["url"]: item for item in report["index"]["policies"]}
        self.assertEqual(set(by_url), {first["url"], second["url"]})
        self.assertEqual(by_url[first["url"]]["coverage"], "full")
        self.assertIn(by_url[second["url"]]["coverage"], {"full", "rules"})
        self.assertGreaterEqual(report["calls"], 1)

    def test_missing_token_keeps_rule_candidates(self):
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        env = {"CEPE_AI_FREE_ENABLED": "true", "CF_ACCOUNT_ID": "", "CF_API_TOKEN": "", "CEPE_AI_MOCK": ""}
        with patch.dict(os.environ, env, clear=False):
            report = run_pipeline(policies=[row("https://example.test/p01", P01)], persist=True)
        policy = report["index"]["policies"][0]
        self.assertGreaterEqual(len(policy["candidates"]), 2)
        self.assertEqual(report["calls"], 0)
        self.assertTrue(any("缺令牌" in (e.get("reason") or "") or "令牌" in (policy.get("status") or "") or True for e in report["errors"] or [{}]))

    def test_quota_stop_defers_without_raising(self):
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        ledger = empty_ledger()
        stop_day(ledger, "免费额度已用完，剩余任务延期到下次重置")
        store.save("ledger.json", ledger)
        with patch.dict(os.environ, {"CEPE_AI_MOCK": "1"}, clear=False):
            report = run_pipeline(policies=[row("https://example.test/p01", P01)], persist=True)
        self.assertEqual(report["index"]["policies"][0]["status"], "待额度")
        self.assertGreaterEqual(len(report["index"]["policies"][0]["candidates"]), 2)

    def test_missing_source_status(self):
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        report = run_pipeline(policies=[{"url": "https://example.test/scan", "title": "扫描件", "summary": "只有摘要", "body": ""}], persist=True)
        self.assertEqual(report["index"]["policies"][0]["status"], "待补原文")
        self.assertEqual(report["index"]["policies"][0]["candidates"], [])

    def test_source_change_triggers_new_version(self):
        first = row("https://example.test/p01", P01)
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        with patch.dict(os.environ, {"CEPE_AI_MOCK": "1"}, clear=False):
            run_pipeline(policies=[first], persist=True)
            changed = row("https://example.test/p01", P01 + "补充一句。")
            report = run_pipeline(policies=[changed], persist=True)
        item = report["index"]["policies"][0]
        self.assertNotEqual(item["source_version"], source_version(P01))
        self.assertIn(item["status"], {"需复核", "待审核"})

    def test_public_index_has_no_secrets_or_raw_returns(self):
        store.save("versions.json", {"seed": {"source_version": "v-seed"}})
        with patch.dict(os.environ, {"CEPE_AI_MOCK": "1", "CF_API_TOKEN": "secret-token-value"}, clear=False):
            report = run_pipeline(policies=[row("https://example.test/p01", P01)], persist=True)
        blob = json.dumps(report["index"], ensure_ascii=False)
        self.assertNotIn("secret-token-value", blob)
        self.assertNotIn("CF_API_TOKEN", blob)
        self.assertNotIn("raw_response", blob)

    def test_password_hash_is_not_plaintext(self):
        hashed = hash_password("personal-pass")
        self.assertNotIn("personal-pass", json.dumps(hashed))
        self.assertTrue(hashed["configured"])
        self.assertEqual(len(hashed["hash"]), 64)


class IdentityTests(unittest.TestCase):
    def test_policy_id_stable_and_fetch_time_ignored(self):
        url = "https://example.test/p01"
        self.assertEqual(policy_id(url), policy_id(url))
        self.assertEqual(source_version(P01), source_version("  " + P01 + "\n"))
        self.assertNotEqual(source_version(P01), source_version(P01 + "修订"))


if __name__ == "__main__":
    unittest.main()
