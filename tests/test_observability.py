import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.observability import summarize_usage
from app.observability.__main__ import main


def usage(**fields):
    return json.dumps({"event": "llm_usage", "feature": "investigation", "model": "deepseek-flash",
                       "run_id": "IR-one", "attempt": 1, "status_code": 200, "duration_ms": 10,
                       "input_tokens": 100, "output_tokens": 20, "total_tokens": 120,
                       "cache_hit_tokens": 60, "cache_miss_tokens": 40, **fields})


class UsageSummaryTests(unittest.TestCase):
    def test_unknown_retry_usage_retains_known_subtotals_without_claiming_total(self):
        result = summarize_usage([
            usage(status_code=503, error_code="provider_error", input_tokens=None, output_tokens=None,
                  total_tokens=None, cache_hit_tokens=None, cache_miss_tokens=None, duration_ms=30),
            usage(attempt=2, duration_ms=50),
        ])
        summary = result["summary"]
        self.assertEqual(summary["http_attempts"], 2)
        self.assertEqual(summary["retry_http_attempts"], 1)
        self.assertEqual(summary["error_attempts"], 1)
        self.assertEqual(summary["tokens"]["total_tokens"], {"known_sum": 120, "unknown_attempts": 1, "total": None})
        self.assertEqual(summary["tokens"]["cache_hit_tokens"]["total"], None)
        self.assertEqual(summary["status_codes"], {"200": 1, "503": 1})
        self.assertEqual(summary["http_duration_ms"]["p50"], 40)
        self.assertEqual(summary["http_duration_ms"]["p95"], 49)

    def test_known_totals_and_cache_are_added_per_attempt_not_by_retry_number(self):
        summary = summarize_usage([usage(), usage(attempt=2)])["summary"]
        self.assertEqual(summary["tokens"]["total_tokens"]["total"], 240)
        self.assertEqual(summary["tokens"]["input_tokens"]["total"], 200)
        self.assertEqual(summary["tokens"]["cache_hit_tokens"]["total"], 120)
        self.assertEqual(summary["tokens"]["cache_miss_tokens"]["total"], 80)
        self.assertEqual(summary["http_attempts"], 2)

    def test_auto_groups_runs_before_requests_and_tracks_unattributed_legacy_logs(self):
        result = summarize_usage([
            usage(request_id="request-1"), usage(request_id="request-2"),
            usage(run_id="IR-two", request_id="request-3"),
            usage(run_id=None, event_id="EV-one"), usage(run_id=None),
        ])
        groups = {tuple(row["trace"].items()): row for row in result["by_trace"]}
        self.assertEqual(groups[(("run_id", "IR-one"),)]["http_attempts"], 2)
        self.assertEqual(groups[(("run_id", "IR-two"),)]["http_attempts"], 1)
        self.assertEqual(groups[(("event_id", "EV-one"),)]["http_attempts"], 1)
        self.assertEqual(result["unattributed_attempts"], 1)
        self.assertEqual(groups[()]["http_attempts"], 1)

    def test_explicit_grouping_combines_turns_for_one_conversation_or_alert(self):
        lines = [usage(run_id="IR-one", conversation_id="conv-one", alert_id="AL-one"),
                 usage(run_id="IR-two", conversation_id="conv-one", alert_id="AL-one")]
        for field, identifier in (("conversation_id", "conv-one"), ("alert_id", "AL-one")):
            result = summarize_usage(lines, group_by=field)
            self.assertEqual(len(result["by_trace"]), 1)
            self.assertEqual(result["by_trace"][0]["trace"], {field: identifier})
            self.assertEqual(result["by_trace"][0]["tokens"]["total_tokens"]["total"], 240)

    def test_docker_prefix_wrapping_and_unrelated_or_partial_logs_are_safe(self):
        result = summarize_usage([
            "app-1 | " + usage(),
            '\x1b[32mapp-1 |\x1b[0m ' + usage(),
            json.dumps({"log": usage() + "\n", "stream": "stderr"}),
            '{"event":"http_request","request_id":"other"}',
            "server started", "app-1 | {partial", "\n",
        ])
        self.assertEqual(result["summary"]["http_attempts"], 3)
        self.assertEqual((result["lines_read"], result["ignored_lines"], result["malformed_lines"]), (7, 3, 1))

    def test_private_raw_fields_invalid_labels_and_payloads_are_never_reprinted(self):
        secret = "DO NOT PRINT PRIVATE CONTENT"
        result = summarize_usage([
            usage(prompt=secret, arguments={"api_key": secret}, provider_message=secret,
                  run_id=secret, request_id={"private": secret}, error_code=secret,
                  feature=secret, model=secret, finish_reason=secret),
            '{"event":"llm_usage","prompt":"' + secret,
            json.dumps({"event": "other", "body": secret}),
        ])
        output = json.dumps(result)
        self.assertNotIn(secret, output)
        self.assertNotIn("api_key", output)
        self.assertNotIn("provider_message", output)
        self.assertNotIn("arguments", output)
        self.assertEqual(result["by_trace"][0]["trace"], {})
        self.assertEqual(result["summary"]["error_codes"], {"unclassified": 1})

    def test_invalid_numeric_metadata_is_unknown_instead_of_zero(self):
        summary = summarize_usage([usage(total_tokens=True, input_tokens=-1, output_tokens="20",
                                         cache_hit_tokens=None, duration_ms=float("nan"), attempt=False)])["summary"]
        self.assertEqual(summary["tokens"]["total_tokens"]["unknown_attempts"], 1)
        self.assertIsNone(summary["tokens"]["total_tokens"]["total"])
        self.assertIsNone(summary["tokens"]["input_tokens"]["total"])
        self.assertIsNone(summary["tokens"]["output_tokens"]["total"])
        self.assertEqual(summary["http_duration_ms"]["unknown_attempts"], 1)
        self.assertIsNone(summary["http_duration_ms"]["p95"])
        self.assertEqual(summary["attempts_without_retry_metadata"], 1)

    def test_cli_reads_stdin_and_a_file_without_network_or_database(self):
        with patch("sys.stdin", io.StringIO(usage())), patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(main(["--logs", "stdin"]), 0)
            self.assertEqual(json.loads(out.getvalue())["summary"]["http_attempts"], 1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "usage.jsonl"
            path.write_text(usage() + "\n", encoding="utf-8-sig")
            with patch("sys.stdout", new_callable=io.StringIO) as out:
                self.assertEqual(main(["--logs", str(path), "--group-by", "run_id"]), 0)
                self.assertEqual(json.loads(out.getvalue())["by_trace"][0]["trace"], {"run_id": "IR-one"})

    def test_empty_input_reports_no_attempts_without_fabricated_latency(self):
        result = summarize_usage([])
        self.assertEqual(result["summary"]["http_attempts"], 0)
        self.assertEqual(result["by_trace"], [])
        self.assertIsNone(result["summary"]["http_duration_ms"]["mean"])
        with self.assertRaises(ValueError):
            summarize_usage([], group_by="prompt")
