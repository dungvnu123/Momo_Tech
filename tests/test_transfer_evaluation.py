import unittest

from app.ai.evaluation.transfer import evaluate_transfers
from app.ai.evaluation.transfer_cases import transfer_cases
from app.ai.evaluation.transfer_metrics import summarize_transfers
from app.ai.transfer.schemas import TransferCheck, TransferDecision


class EvaluationTests(unittest.IsolatedAsyncioTestCase):
    def test_scenarios_have_valid_inputs_unique_ids_and_no_labels_in_payload(self):
        cases = transfer_cases()
        self.assertGreater(len(cases), 4)
        self.assertEqual(len(cases), len({c["case_id"] for c in cases}))
        self.assertTrue(
            {"legitimate", "recorded_warning", "unverified_signal", "behavioral_signal"}
            <= {c["category"] for c in cases}
        )
        for case in cases:
            TransferCheck.model_validate(case["input"])
            self.assertFalse({"expected", "case_id", "category"} & case["input"].keys())

    async def test_all_errors_are_reported_as_missing_responses_not_perfect_safety(self):
        class Failed:
            async def check_transfer(self, request):
                raise TimeoutError()

        rows = await evaluate_transfers(Failed())
        result = summarize_transfers(rows)
        self.assertEqual(result["response_coverage"], 0)
        self.assertEqual(result["errors"], len(rows))
        self.assertIsNone(result["legitimate_false_alert_rate"])
        self.assertIsNone(result["recorded_warning_missed_rate"])

    async def test_errors_false_alerts_and_misses_are_separate(self):
        class AlwaysAllow:
            async def check_transfer(self, request):
                return TransferDecision(
                    decision="allow", confidence=0.4, reasons=["Synthetic response"], advice="Check"
                )

        result = summarize_transfers(await evaluate_transfers(AlwaysAllow()))
        self.assertEqual(result["response_coverage"], 1)
        self.assertEqual(result["recorded_warning_missed_rate"], 1)
        self.assertEqual(result["legitimate_false_alert_rate"], 0)
        self.assertEqual(result["errors"], 0)
