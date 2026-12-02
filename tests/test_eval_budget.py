import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from unittest.mock import AsyncMock, patch

import httpx

from eval.common import BudgetMeter, EvaluationStopped, append_jsonl, latencies, load_jsonl, resource_error
from eval.eval_investigator import POLICY_FILES, case_source, investigation_policy, parser, resume_matches, source_fingerprint
from eval.eval_shield_novel import load_cases
from eval.eval_transfer import context_at, summarize
from eval.score_ai import score
from eval.shield_common import grade
from app.services.deepseek_client import DeepSeekToolClient
from app.services.tool_llm import ToolMessage


class EvaluationBudgetTests(unittest.TestCase):
    def test_default_cli_is_one_case_preflight_with_no_database_writes(self):
        args = parser().parse_args(["output.jsonl"])
        self.assertEqual((args.limit, args.concurrency), (1, 1))
        self.assertFalse(args.run)
        self.assertFalse(args.persist)

    def test_request_limit_blocks_before_another_http_attempt(self):
        meter = BudgetMeter(max_requests=1, max_tokens=100_000)
        with meter.sample("first"):
            meter.before_request({"max_tokens": 64, "messages": []})
            meter.observe({"total_tokens": 12, "input_tokens": 10, "output_tokens": 2, "status_code": 200})
        with meter.sample("second"):
            with self.assertRaises(EvaluationStopped):
                meter.before_request({"max_tokens": 64, "messages": []})
        self.assertEqual(meter.attempts, 1)
        self.assertEqual(meter.summary()["usage"]["total_tokens"], 12)
        self.assertEqual(meter.sample_resource_error("second"), "evaluation_budget")

    def test_oversized_reservation_is_rejected_without_any_request(self):
        meter = BudgetMeter(max_requests=2, max_tokens=20)
        with self.assertRaises(EvaluationStopped):
            meter.before_request({"max_tokens": 64, "messages": []})
        self.assertEqual(meter.attempts, 0)

    def test_unknown_usage_is_accounted_conservatively_and_balance_error_stops_run(self):
        meter = BudgetMeter(max_requests=3, max_tokens=100_000)
        with meter.sample("a"):
            meter.before_request({"max_tokens": 64})
            meter.observe({"total_tokens": None, "status_code": 402})
        with meter.sample("b"):
            with self.assertRaises(EvaluationStopped):
                meter.before_request({"max_tokens": 64})
        self.assertGreater(meter.accounted_tokens, 64)
        self.assertEqual(meter.summary()["attempts_without_usage"], 1)
        self.assertEqual(meter.sample_resource_error("b"), "insufficient_balance")
        self.assertEqual(meter.sample_resource_error("a"), "insufficient_balance")
        self.assertEqual(resource_error("provider_error_402"), "insufficient_balance")

    def test_resume_preserves_valid_rows_after_an_interrupted_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "evaluation.jsonl"
            path.write_text('{"alert_id":"a"}\n{"alert_id":', encoding="utf-8")
            append_jsonl(path, {"alert_id": "b"})
            rows, invalid = load_jsonl(path)
        self.assertEqual([row["alert_id"] for row in rows], ["a", "b"])
        self.assertEqual(invalid, 1)

    def test_resource_errors_do_not_become_false_negative_ai_cases(self):
        truth = {"fraud_rings": [{"app_ids": ["F", "F2"]}], "victims": [{"app_ids": ["V"]}]}
        rows = [
            {"alert_id": "a", "app_ids": ["F", "V"], "status": "completed", "cluster_level": "suspicious",
             "roles": {"F": "suspected_participant", "V": "possible_victim"}, "victims": ["V"],
             "rule_verdict": "fraud_ring", "rule_members": ["F"], "rule_victims": ["V"], "seconds": 2},
            {"alert_id": "b", "app_ids": ["F2"], "status": "failed", "reason": "provider_error_402", "seconds": .1},
        ]
        result = score(rows, truth)
        self.assertEqual(result["resource_limited_alerts"], 1)
        self.assertEqual(result["quality_evaluable_alerts"], 1)
        self.assertEqual(result["ai_cluster_suspicion"]["fraud_in_scope"], 1)
        self.assertEqual(result["ai_cluster_suspicion"]["victims_as_offenders"], 0)
        self.assertFalse(result["quality_run_complete"])
        self.assertEqual(score([], truth)["completion_rate"], None)

    def test_shield_format_failures_remain_visible_and_resource_cases_are_separate(self):
        rows = [
            {"truth": {"label": "scam"}, "ai": None, "status": "failed"},
            {"truth": {"label": "victim"}, "ai": None, "resource_error": "insufficient_balance"},
        ]
        result = grade(rows, "ai")
        self.assertEqual((result["cases"], result["model_errors"], result["resource_limited"]), (2, 1, 1))
        self.assertEqual(result["victim_total"], 1)
        self.assertEqual(result["response_coverage"], 0)
        self.assertEqual(result["quality_evaluable_cases"], 1)

    def test_completion_requires_full_assessment_not_only_terminal_status(self):
        truth = {"fraud_rings": [], "victims": [{"app_ids": ["V"]}]}
        base = {"app_ids": ["V", "N"], "status": "completed", "seconds": 1,
                "roles": {"V": "possible_victim", "N": "undetermined"}}
        coverage = {"scope_size": 2, "assessed": 2, "unassessed_app_ids": [], "scope_truncated": False}
        rows = [
            {**base, "alert_id": "full", "assessment_coverage": coverage},
            {**base, "alert_id": "partial", "assessment_coverage": {**coverage, "assessed": 1, "unassessed_app_ids": ["N"]}},
            {**base, "alert_id": "truncated", "assessment_coverage": {**coverage, "scope_truncated": True}},
            {**base, "alert_id": "historical_unknown"},
            {**base, "alert_id": "missing_fields", "assessment_coverage": {"scope_size": 2, "assessed": 2}},
        ]
        result = score(rows, truth)
        self.assertEqual(result["terminal_completed_alerts"], 5)
        self.assertEqual(result["completed_alerts"], 1)
        self.assertEqual(result["partial_assessment_alerts"], 2)
        self.assertEqual(result["coverage_unknown_alerts"], 2)
        self.assertEqual(result["completion_rate"], .2)
        self.assertEqual(result["ai_individual_roles"]["victims_recognized"], 1)

    def test_exhausted_provider_unavailability_is_not_a_model_accuracy_failure(self):
        truth = {"fraud_rings": [{"app_ids": ["F"]}], "victims": []}
        for code in (500, 502, 503, 504):
            with self.subTest(code=code):
                result = score([{"alert_id": "unavailable", "app_ids": ["F"], "status": "failed",
                                 "reason": "provider_error_" + str(code), "seconds": 1}], truth)
                self.assertEqual(result["resource_limited_alerts"], 1)
                self.assertEqual(result["quality_evaluable_alerts"], 0)
                self.assertEqual(result["ai_individual_roles"]["fraud_in_scope"], 0)
                self.assertEqual(result["model_failure_reasons"], {})

    def test_partial_coverage_cannot_hide_an_accusation_in_legacy_members(self):
        truth = {"fraud_rings": [], "victims": [{"app_ids": ["V"]}]}
        row = {"alert_id": "partial", "app_ids": ["V", "N"], "status": "completed", "seconds": 1,
               "members": ["V"], "roles": {}, "assessment_coverage": {
                   "scope_size": 2, "assessed": 1, "unassessed_app_ids": ["N"], "scope_truncated": False}}
        result = score([row], truth)
        self.assertEqual(result["completed_alerts"], 0)
        self.assertEqual(result["ai_individual_roles"]["victims_as_offenders"], 1)

    def test_latency_excludes_resource_failures_and_novel_cases_are_labelled_synthetic(self):
        result = latencies([{"status": "completed", "seconds": 1}, {"status": "completed", "seconds": 3},
                            {"status": "resource_limited", "seconds": .01}])
        self.assertEqual(result, {"successful_cases": 2, "p50_seconds": 2, "p95_seconds": 2.9})
        cases = load_cases()
        self.assertEqual(len(cases), 24)
        self.assertEqual(len({case["case_id"] for case in cases}), 24)
        self.assertTrue(all(case["source_kind"] == "synthetic_novel" for case in cases))

    def test_historical_transfer_context_excludes_future_and_other_bank_reports(self):
        source = {"created_at": "2026-11-01T09:20:00", "disbursed_at": "2026-11-01T09:00:00",
                  "to_type": "bank", "to_bank": "ACB", "to_id": "001234567890", "to_name": "OTHER PERSON",
                  "borrower_name": "BORROWER", "amount": "900000", "loan_amount": "1000000",
                  "recipient_in_contacts": "False", "contact_saved_minutes_ago": "", "prior_transfers_to_recipient": "0",
                  "simo_flag": "False"}
        reports = []
        for at, bank in (("2026-11-01T09:10:00", "ACB"), ("2026-11-01T09:30:00", "ACB"), ("2026-11-01T09:10:00", "VCB"),
                         ("2026-11-01T08:30:00+00:00", "ACB")):
            reports.append({"reported_at": at, "analysis": json.dumps({"verdict": "scam", "canonical_indicators": [f"account:bank:{bank}:001234567890"]})})
        context = context_at(source, reports)
        self.assertEqual(context["times_reported"], 1)
        self.assertEqual(context["minutes_after_disbursal"], 20)
        self.assertFalse({"group", "app_id", "expected", "truth"} & context.keys())
        result = summarize([{"group": "normal", "status": "failed"}])
        self.assertEqual(result["normal"]["response_coverage"], 0)
        self.assertEqual(result["normal"]["combined"]["held"], 0)


class EvaluationHTTPBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_budget_stops_the_adapters_http_retry_before_it_spends_again(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(503, json={"error": {"message": "busy"}})

        original = httpx.AsyncClient
        transport = httpx.MockTransport(handler)
        meter = BudgetMeter(max_requests=1, max_tokens=100_000)
        client = meter.attach(DeepSeekToolClient(api_key="test-only", model="deepseek-flash"))
        with patch("app.services.deepseek_client.httpx.AsyncClient", side_effect=lambda **kwargs: original(transport=transport, **kwargs)), \
                patch("app.services.deepseek_client.asyncio.sleep", new_callable=AsyncMock):
            with meter.sample("one"):
                with self.assertRaises(EvaluationStopped):
                    await client.complete([ToolMessage(role="user", content="Check")], [])
        self.assertEqual(len(requests), 1)
        self.assertEqual(meter.attempts, 1)
        self.assertEqual(meter.records[0]["status_code"], 503)
        self.assertEqual(meter.sample_resource_error("one"), "evaluation_budget")


class InvestigationResumeTests(unittest.TestCase):
    def test_policy_tracks_prompt_resource_edits_additions_deletions_and_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in POLICY_FILES:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("original", encoding="utf-8")

            def policy():
                return investigation_policy("deepseek-flash", "source", False, source_root=root)

            initial = policy()
            for name, original, changed in (
                ("app/agents/investigation/prompts/request.md", "Chỉ đọc nguồn đã có.", "Chỉ dẫn nguồn đã đọc."),
                ("app/backend/prompts/tools.json", '{"read":"Đọc bằng chứng."}', '{"read":"Đọc đúng bằng chứng."}'),
            ):
                with self.subTest(resource=name):
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(original, encoding="utf-8")
                    added = policy()
                    self.assertNotEqual(initial, added)
                    self.assertEqual(added, policy())
                    path.write_text(changed, encoding="utf-8")
                    edited = policy()
                    self.assertNotEqual(added, edited)
                    path.unlink()
                    self.assertNotEqual(edited, policy())
                    self.assertEqual(initial, policy())
            loader = root / "app/utils/prompt.py"
            loader.write_text("changed loader", encoding="utf-8")
            self.assertNotEqual(initial, policy())

    def test_policy_changes_when_context_workflow_or_guard_code_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in POLICY_FILES:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("original", encoding="utf-8")
            previous = investigation_policy("deepseek-flash", "source", False, source_root=root)
            for name in ("app/agents/investigation/context.py", "app/agents/investigation/workflow.py",
                         "app/backend/evidence/validation.py", "app/services/json_payload.py"):
                (root / name).write_text("changed", encoding="utf-8")
                current = investigation_policy("deepseek-flash", "source", False, source_root=root)
                self.assertNotEqual(previous, current, name)
                previous = current

    def test_source_fingerprint_tracks_cutoff_baseline_facts_and_review_order(self):
        alert = {"alert_id": "A", "ts": "2026-11-01T09:00:00", "app_ids": ["X", "Y"]}
        baseline = {"alert_id": "A", "body": '{"mode":"mock","members":["X"]}'}
        snapshot = {"ok": True, "data": {
            "totals": {"transfer_amount": 100}, "coverage": {"scope_complete": True},
            "review_context": {"captured_at": "first", "total": 2},
            "staff_reviews": [{"record_id": "r2", "revision": 2}, {"record_id": "r1", "revision": 1}],
        }}
        apps = [{"app_id": "X", "amount": "100"}, {"app_id": "Y", "amount": "200"}]
        original = source_fingerprint(alert, baseline, snapshot, apps)
        same = json.loads(json.dumps(snapshot))
        same["data"]["review_context"]["captured_at"] = "later"
        self.assertEqual(original, source_fingerprint(alert, baseline, same, list(reversed(apps))))
        same["data"]["staff_reviews"].reverse()
        self.assertNotEqual(original, source_fingerprint(alert, baseline, same, apps))
        for changed_alert, changed_baseline, changed_snapshot, changed_apps in (
            ({**alert, "ts": "2026-11-01T10:00:00"}, baseline, snapshot, apps),
            (alert, {**baseline, "body": '{"mode":"mock","members":[]}'}, snapshot, apps),
            (alert, baseline, {"ok": True, "data": {**snapshot["data"], "totals": {"transfer_amount": 101}}}, apps),
            (alert, baseline, snapshot, [{"app_id": "X", "amount": "101"}, apps[1]]),
        ):
            self.assertNotEqual(original, source_fingerprint(changed_alert, changed_baseline, changed_snapshot, changed_apps))

    def test_random_recipient_aliases_and_capture_times_do_not_break_resume(self):
        class Store:
            def alert(self, identifier):
                return {"alert_id": identifier, "ts": "2026-11-01T09:00:00", "app_ids": ["X"]}

            def apps(self, identifiers):
                return [{"app_id": "X", "amount": "100"}]

        class Context:
            def __init__(self, store, alert):
                self.ids, self.tokens = alert["app_ids"], {}

            def token(self, value):
                self.tokens[value] = "recipient_" + uuid4().hex
                return self.tokens[value]

            def call(self, name, arguments):
                recipients = [{"node_id": self.token(("bank", bank, "123")), "amount": 100} for bank in ("ACB", "VCB")]
                return {"ok": True, "data": {"recipients": sorted(recipients, key=lambda row: row["node_id"]),
                                              "review_context": {"captured_at": uuid4().hex}}}

        baseline = {"alert_id": "A", "body": '{"mode":"mock"}'}
        with patch("eval.eval_investigator.BackendAgentTools", Context):
            _, first = case_source(Store(), baseline)
            _, second = case_source(Store(), baseline)
        self.assertEqual(first, second)

    def test_resume_requires_both_policy_and_readable_source_to_match(self):
        row = {"evaluation_signature": "policy", "source_signature": "source", "status": "completed"}
        self.assertTrue(resume_matches(row, "policy", "source"))
        self.assertFalse(resume_matches(row, "new-policy", "source"))
        self.assertFalse(resume_matches(row, "policy", "new-source"))
        self.assertFalse(resume_matches(row, "policy", None))
        self.assertFalse(resume_matches({**row, "resource_error": "insufficient_balance"}, "policy", "source"))


if __name__ == "__main__":
    unittest.main()
