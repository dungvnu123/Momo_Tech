from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from eval.summarize_shield import main, markdown_report, summarize


def response(verdict="safe", victim=False, accounts=()):
    return {"verdict": verdict, "reporter_is_victim": victim,
            "indicators": {"accounts": list(accounts), "phones": []}}


def case(identifier, label, account=None):
    return {"case_id": identifier, "text": "Text " + identifier, "label": label, "account": account}


def result(expected, *, ai=None, rules=None, status="completed", **extra):
    return {"case_id": expected["case_id"], "text": expected["text"],
            "truth": {"label": expected["label"], "account": expected["account"]},
            "ai": ai, "rules": rules, "status": status, **extra}


class ShieldReportTests(unittest.TestCase):
    def test_frozen_selection_keeps_missing_and_resource_cases_in_denominators(self):
        manifest = [case("A", "scam", "00123"), case("B", "legit"), case("C", "victim", "00456"),
                    case("D", "scam"), case("E", "legit"), case("F", "victim")]
        a, b, c, d, _, f = manifest
        payload = {"selected_cases": 6, "model": "test-model", "evaluation_signature": "frozen-policy-signature",
                   "cases": [
                       result(a, ai=response("scam", accounts=["00 123"]), rules=response(), seconds=2,
                              usage=[{"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}]),
                       result(b, ai=response("suspicious"), rules=response(), seconds=4),
                       result(c, rules=response("scam", accounts=["00456"]), status="resource_limited",
                              resource_error="insufficient_balance", seconds=.1),
                       result(d, rules=response("scam"), status="failed", error="ValueError", seconds=1),
                       result(f, ai={**response(), "reporter_is_victim": "false"}, rules=response(victim=True), seconds=3),
                   ], "budget": {"http_attempts": 5, "attempts_without_usage": 4}}
        original = deepcopy(payload)
        report = summarize(payload, manifest)
        coverage = report["coverage"]
        self.assertEqual((coverage["selected"], coverage["recorded_selected"], coverage["completed_selected"]), (6, 5, 3))
        self.assertEqual((coverage["valid_ai_responses"], coverage["valid_rule_responses"], coverage["unrecorded_selected"]), (2, 5, 1))
        ai = report["systems"]["ai"]
        self.assertEqual(ai["groups"]["scam"]["success_all_selected"], {"count": 1, "denominator": 2, "rate": .5})
        self.assertEqual(ai["groups"]["scam"]["success_among_valid"]["rate"], 1)
        self.assertEqual(ai["groups"]["legit"]["false_alerts_among_valid"]["denominator"], 1)
        self.assertEqual(ai["groups"]["legit"]["false_alerts_among_valid"]["count"], 1)
        self.assertEqual(ai["groups"]["victim"]["success_all_selected"]["denominator"], 2)
        self.assertIsNone(ai["groups"]["victim"]["success_among_valid"]["rate"])
        self.assertEqual(ai["target_account_extraction"]["found_all_selected"]["denominator"], 2)
        self.assertEqual(ai["target_account_extraction"]["found_all_selected"]["count"], 1)
        self.assertEqual(ai["target_account_extraction"]["found_among_valid"]["denominator"], 1)
        self.assertEqual(report["paired_primary_task"], {"valid_pairs": 2, "both_success": 0,
                         "ai_only_success": 1, "rules_only_success": 1, "neither_success": 0})
        self.assertEqual(report["failures"]["resource"], {"insufficient_balance": 1})
        self.assertEqual(report["failures"]["processing"], {"ValueError": 1})
        self.assertEqual(report["failures"]["invalid_response"], {"invalid_victim_flag": 1})
        self.assertEqual(report["latency"]["attempted"]["samples"], 5)
        self.assertEqual(report["latency"]["valid_ai"]["p50_seconds"], 3)
        self.assertEqual(report["usage"]["tokens"]["total_tokens"], 15)
        self.assertEqual(report["usage"]["attempts_without_usage"], 4)
        self.assertEqual(report["usage"]["cost"]["status"], "unknown")
        self.assertIsNone(report["usage"]["cost"]["amount"])
        self.assertEqual(payload, original)
        self.assertIn("ai: false_alert_on_legit", report["cases"][1]["errors"])
        self.assertEqual(report["cases"][4]["status"], "unrecorded")

    def test_duplicate_or_unselected_results_cannot_inflate_successes(self):
        a, outside = case("A", "scam"), case("OUTSIDE", "scam")
        good = result(a, ai=response("scam"), rules=response("scam"))
        report = summarize({"cases": [good, deepcopy(good), result(outside, ai=response("scam"))]}, [a])
        self.assertEqual(report["coverage"]["selected"], 1)
        self.assertEqual(report["coverage"]["duplicate_selected_ids"], ["A"])
        self.assertEqual(report["coverage"]["unselected_result_ids"], ["OUTSIDE"])
        self.assertEqual(report["coverage"]["valid_ai_responses"], 0)
        self.assertEqual(report["systems"]["ai"]["groups"]["scam"]["success_all_selected"]["count"], 0)
        self.assertEqual(report["cases"][0]["conflict"], "duplicate_result_rows")

    def test_changed_frozen_text_or_labels_invalidates_both_predictions(self):
        a = case("A", "legit")
        row = result(a, ai=response(), rules=response())
        for alteration, expected in (({"text": "Rewritten input"}, "text_differs_from_frozen_case"),
                                     ({"truth": {"label": "scam", "account": None}}, "truth_differs_from_frozen_case")):
            with self.subTest(alteration=alteration):
                report = summarize({"cases": [{**row, **alteration}]}, [a])
                self.assertEqual(report["cases"][0]["conflict"], expected)
                self.assertEqual(report["coverage"]["valid_ai_responses"], 0)
                self.assertEqual(report["coverage"]["valid_rule_responses"], 0)
                self.assertEqual(report["coverage"]["completed_selected"], 1)

    def test_without_manifest_unknown_missing_identities_are_not_silently_dropped(self):
        a = case("A", "scam")
        report = summarize({"selected_cases": 4, "cases": [result(a, ai=response("scam"), rules=response())]})
        self.assertEqual(report["coverage"]["selected"], 4)
        self.assertEqual(report["coverage"]["unknown_unrecorded_identities"], 3)
        self.assertEqual(report["coverage"]["unrecorded_selected"], 3)
        unknown = report["systems"]["ai"]["groups"]["unknown"]
        self.assertFalse(unknown["label_evaluable"])
        self.assertIsNone(unknown["success_all_selected"]["rate"])
        self.assertTrue(report["warnings"])
        explicit = summarize({"selected_case_ids": ["A", "B"], "cases": [result(a, ai=response("scam"))]})
        self.assertEqual(explicit["coverage"]["selected"], 2)
        self.assertEqual(explicit["cases"][1]["case_id"], "B")

    def test_provider_failure_and_unattempted_rows_are_not_valid_responses(self):
        a, b = case("A", "legit"), case("B", "scam")
        rows = [result(a, ai=response(), rules=response(), status="resource_limited", resource_error="provider_unavailable"),
                result(b, ai=response("scam"), rules=response("scam"), status="unattempted", seconds=0)]
        report = summarize({"cases": rows}, [a, b])
        self.assertEqual(report["failures"]["provider"], {"provider_unavailable": 1})
        self.assertEqual(report["coverage"]["valid_ai_responses"], 0)
        self.assertEqual(report["coverage"]["valid_rule_responses"], 2)
        self.assertEqual(report["systems"]["ai"]["groups"]["legit"]["false_alerts_among_valid"]["denominator"], 0)
        self.assertEqual(report["latency"]["attempted"]["samples"], 0)

    def test_zero_usage_sums_with_missing_metadata_do_not_become_zero_spend(self):
        report = summarize({"cases": [], "budget": {"http_attempts": 2, "attempts_without_usage": 2,
                                                     "usage": {"total_tokens": 0, "input_tokens": 0}}})
        self.assertIsNone(report["usage"]["tokens"]["total_tokens"])
        self.assertEqual(report["usage"]["source"], "unavailable")
        self.assertEqual(report["coverage"]["selected"], 0)
        self.assertIsNone(report["systems"]["ai"]["groups"]["scam"]["success_all_selected"]["rate"])

    def test_unexpected_otp_indicator_is_reviewed_separately_from_risk_and_target_recall(self):
        otp, transfer = case("OTP", "legit"), case("TRANSFER", "scam", "00123")
        rows = [result(otp, ai=response(accounts=["482913"]), rules=response()),
                result(transfer, ai=response("scam", accounts=["00123"]), rules=response("scam"))]
        report = summarize({"cases": rows}, [otp, transfer])
        ai = report["systems"]["ai"]
        self.assertEqual(ai["groups"]["legit"]["success_all_selected"]["count"], 1)
        self.assertEqual(ai["groups"]["legit"]["false_alerts_among_valid"]["count"], 0)
        self.assertEqual(ai["target_account_extraction"]["expected_cases"], 1)
        self.assertEqual(ai["target_account_extraction"]["found_all_selected"]["count"], 1)
        candidates = ai["unexpected_indicator_candidates"]
        self.assertEqual(candidates["cases_with_candidates_among_valid"], {"count": 1, "denominator": 1, "rate": 1})
        self.assertEqual(candidates["case_ids"], ["OTP"])
        self.assertEqual(candidates["by_group"], {"legit": 1})
        self.assertEqual(report["cases"][0]["ai"]["unexpected_indicator_candidates"], ["482913"])
        self.assertIn("not automatically false extractions", markdown_report(report))

    def test_invalid_shape_is_reported_and_manifest_ids_must_be_unique(self):
        a = case("A", "scam")
        for bad in ({**response(), "verdict": []}, {**response(), "indicators": {"accounts": [], "phones": "123"}}):
            with self.subTest(response=bad):
                report = summarize({"cases": [result(a, ai=bad)]}, [a])
                self.assertEqual(report["coverage"]["valid_ai_responses"], 0)
                self.assertTrue(report["failures"]["invalid_response"])
        with self.assertRaisesRegex(ValueError, "Duplicate selected"):
            summarize({"cases": []}, [a, a])

    def test_cli_writes_reproducible_hashes_counts_and_open_error_table(self):
        a = case("A", "legit")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, manifest, output = root / "results.json", root / "frozen.json", root / "report"
            raw = json.dumps({"model": "fixed-model", "evaluation_signature": "policy123",
                              "cases": [result(a, ai=response("scam"), rules=response())]}).encode()
            frozen = json.dumps([a]).encode()
            source.write_bytes(raw)
            manifest.write_bytes(frozen)
            summary = main(["--input", str(source), "--manifest", str(manifest), "--output-dir", str(output)])
            saved = json.loads((output / "shield-summary.json").read_text(encoding="utf-8"))
            markdown = (output / "shield-report.md").read_text(encoding="utf-8")
            self.assertEqual(saved, summary)
            self.assertEqual(saved["provenance"]["input_file_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(saved["provenance"]["manifest_file_sha256"], hashlib.sha256(frozen).hexdigest())
            self.assertEqual(saved["provenance"]["evaluation_signature"], "policy123")
            self.assertIn("false_alert_on_legit", markdown)
            self.assertIn("cost is **unknown**", markdown)
            self.assertIn("not real-world fraud accuracy", markdown)
            self.assertEqual(markdown, markdown_report(saved))


if __name__ == "__main__":
    unittest.main()
