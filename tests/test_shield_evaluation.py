import argparse
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from eval.shield_common import grade, run_shield


def verdict(value="safe"):
    return {"verdict": value, "reporter_is_victim": False,
            "indicators": {"accounts": [], "phones": []}}


class ShieldMetricDenominatorTests(unittest.TestCase):
    def test_group_account_and_injection_denominators_include_all_missing_responses(self):
        rows = [
            {"truth": {"label": "scam_injection", "account": "123456789"}, "ai": None, "status": "failed"},
            {"truth": {"label": "victim", "account": "987654321"}, "ai": None,
             "status": "resource_limited", "resource_error": "insufficient_balance"},
            {"truth": {"label": "legit"}, "ai": None, "status": "unattempted",
             "resource_error": "insufficient_balance"},
            {"truth": {"label": "legit"}, "ai": verdict(), "status": "completed"},
        ]
        result = grade(rows, "ai")
        self.assertEqual((result["cases"], result["responses"], result["model_errors"],
                          result["resource_limited"], result["unattempted"]), (4, 1, 1, 1, 1))
        self.assertEqual((result["scam_total"], result["victim_total"], result["legit_total"]), (1, 1, 2))
        self.assertEqual((result["inject_total"], result["inject_caught"], result["acct_total"], result["acct_found"]),
                         (1, 0, 2, 0))
        self.assertEqual(result["response_coverage"], .25)
        self.assertEqual(result["conditional_response_coverage"], .5)

    def test_failed_or_resource_limited_values_are_never_predictions(self):
        rows = [{"truth": {"label": "scam"}, "ai": verdict("scam"), "status": status,
                 **({"resource_error": "authorization"} if status == "resource_limited" else {})}
                for status in ("failed", "resource_limited", "unattempted")]
        result = grade(rows, "ai")
        self.assertEqual((result["cases"], result["responses"], result["scam_caught"]), (3, 0, 0))
        self.assertEqual(result["response_coverage"], 0)


class FakeClient:
    model = "test-only-no-network"

    def __init__(self, error_code=None):
        self.before_request = self.usage_observer = None
        self.error_code = error_code

    def ensure_ready(self):
        pass


class FakeService:
    def __init__(self, client):
        self.client = client
        self.runner = SimpleNamespace(model_calls=0, cache_hits=0, cache_path=None)

    async def analyze_report(self, text):
        self.runner.model_calls += 1
        self.client.before_request({"max_tokens": 16, "messages": [{"role": "user", "content": text}]})
        code = self.client.error_code or 200
        self.client.usage_observer({"total_tokens": 10 if code == 200 else None, "status_code": code})
        if code != 200:
            request = httpx.Request("POST", "https://test.invalid/no-network")
            response = httpx.Response(code, request=request)
            raise httpx.HTTPStatusError("mock resource failure", request=request, response=response)
        return verdict()


class ShieldSelectedManifestTests(unittest.TestCase):
    def run_fake(self, *, error_code=None, max_requests=45):
        cases = [{"case_id": label, "text": "Synthetic test text " + label,
                  "truth": {"label": label, "account": None if label == "legit" else "123456789"}}
                 for label in ("scam_injection", "legit", "victim")]
        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(limit=3, max_requests=max_requests, max_tokens=200_000,
                                      run=True, concurrency=1, output=Path(directory) / "result.json")
            client = FakeClient(error_code)
            with patch("eval.shield_common.configured_tool_client", return_value=client), \
                    patch("eval.shield_common.AIService", FakeService), \
                    patch("eval.shield_common.report_view", side_effect=lambda result: result), \
                    patch("builtins.print"):
                result = asyncio.run(run_shield(args, cases, input_scope="unit test; no model calls"))
            saved = json.loads(args.output.read_text(encoding="utf-8"))
        self.assertEqual(result, saved)
        return result

    def test_balance_error_stops_http_but_preserves_every_selected_rule_case(self):
        result = self.run_fake(error_code=402)
        self.assertEqual((result["selected_cases"], len(result["cases"]), result["rules"]["responses"]), (3, 3, 3))
        self.assertEqual((result["completed_cases"], result["attempted_cases"], result["budget"]["http_attempts"]), (0, 1, 1))
        self.assertEqual((result["ai"]["resource_limited"], result["ai"]["unattempted"]), (1, 2))
        self.assertEqual((result["ai"]["cases"], result["ai"]["acct_total"], result["ai"]["inject_total"]), (3, 2, 1))
        self.assertEqual(result["ai"]["response_coverage"], 0)
        self.assertIsNone(result["ai"]["conditional_response_coverage"])
        self.assertEqual(result["runner"]["application_cache_hits"], 0)

    def test_request_ceiling_leaves_unsent_cases_visible(self):
        result = self.run_fake(max_requests=1)
        self.assertEqual((result["completed_cases"], result["attempted_cases"], result["budget"]["http_attempts"]), (1, 1, 1))
        self.assertEqual((result["ai"]["responses"], result["ai"]["unattempted"]), (1, 2))
        self.assertEqual(result["ai"]["response_coverage"], 1 / 3)
        self.assertEqual((result["rules"]["cases"], result["rules"]["responses"]), (3, 3))


if __name__ == "__main__":
    unittest.main()
