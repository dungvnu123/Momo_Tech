import copy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.backend.staff.sessions import make_session
from app.controller.ai import router


class FakeUsageStore:
    def __init__(self, records):
        self.records = records
        self.snapshots = 0

    def snapshot(self):
        self.snapshots += 1
        return {"records": copy.deepcopy(self.records), "storage": {
            "retained_records": len(self.records), "max_records": 1000, "dropped_records": 0,
            "persistence_enabled": True, "persistence_available": True, "persistence_degraded": False,
            "history_loaded_records": 2, "queue_size": 0, "path": "DO_NOT_RETURN_PRIVATE_PATH",
        }}


class StaffStore:
    def __init__(self):
        self.user = {"user_id": "a" * 32, "session_version": 1, "active": True, "role": "viewer"}
        self.reads = 0

    def q(self, query, *parameters):
        if not query.startswith("SELECT * FROM staff_users"):
            raise AssertionError("Unexpected database access")
        self.reads += 1
        return [dict(self.user)] if parameters == (self.user["user_id"], 1) else []

    def run(self, *args):
        raise AssertionError("Observability must not write to the database")


class ObservabilityApiTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.store = FakeUsageStore([])
        self.staff = StaffStore()
        self.app = FastAPI()
        self.app.state.ai_usage_store = self.store
        self.app.state.backend_tools = self.staff
        self.app.state.web_security = SimpleNamespace(password="private", secret=b"fake-test-secret")
        self.app.state.tool_llm_client = SimpleNamespace(complete=AsyncMock(side_effect=AssertionError("No model calls")))
        self.app.include_router(router)
        self.client = self.enterContext(TestClient(self.app))
        self.client.cookies.set("tl_staff", make_session(self.staff.user, self.app.state.web_security.secret))

    def tearDown(self):
        self.app.state.tool_llm_client.complete.assert_not_called()

    def record(self, identifier, minutes=1, **fields):
        return {"event": "llm_usage", "record_id": identifier,
                "timestamp": (self.now - timedelta(minutes=minutes)).isoformat(),
                "feature": "investigation", "model": "deepseek-flash", "run_id": "IR-one",
                "attempt": 1, "status_code": 200, "duration_ms": 20,
                "input_tokens": 100, "output_tokens": 20, "total_tokens": 120,
                "cache_hit_tokens": 60, "cache_miss_tokens": 40, **fields}

    def get(self, endpoint="usage", **parameters):
        return self.client.get("/api/ai/observability/" + endpoint, params=parameters)

    def test_summary_preserves_unknown_usage_and_safe_metadata_without_writes(self):
        self.store.records = [self.record("r1", 2, request_id="request-1", status_code=503,
                                          error_code="provider_error", input_tokens=None, output_tokens=None,
                                          total_tokens=None, cache_hit_tokens=None, cache_miss_tokens=None),
                              self.record("r2", 1, attempt=2, request_id="request-2")]
        before = copy.deepcopy(self.store.records)
        response = self.get()
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(self.store.snapshots, 1)
        self.assertEqual(body["summary"]["http_attempts"], 2)
        self.assertEqual(body["summary"]["retry_http_attempts"], 1)
        self.assertEqual(body["summary"]["error_attempts"], 1)
        self.assertEqual(body["summary"]["tokens"]["total_tokens"], {"known_sum": 120, "unknown_attempts": 1, "total": None})
        self.assertEqual(body["by_trace"][0]["trace"], {"run_id": "IR-one"})
        self.assertEqual(body["by_trace"][0]["trace_ids"]["request_id"], ["request-1", "request-2"])
        self.assertEqual(body["storage"]["retained_records"], 2)
        self.assertNotIn("DO_NOT_RETURN_PRIVATE_PATH", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.store.records, before)

    def test_filters_use_exact_trace_and_feature_with_a_fixed_time_window(self):
        self.store.records = [self.record("old", 180), self.record("recent", 30, request_id="exact-request"),
                              self.record("other", 20, feature="shield", run_id="IR-two", request_id="request-other")]
        body = self.get(hours=2, feature="investigation", trace_id="exact-request", group_by="request_id").json()
        self.assertEqual(body["summary"]["http_attempts"], 1)
        self.assertEqual(body["by_trace"][0]["trace"], {"request_id": "exact-request"})
        self.assertEqual(self.get(trace_id="exact").json()["summary"]["http_attempts"], 0)
        self.assertEqual(self.get(feature="invest").json()["summary"]["http_attempts"], 0)
        until = (self.now - timedelta(minutes=25)).isoformat()
        self.assertEqual(self.get(until=until).json()["summary"]["http_attempts"], 2)

    def test_group_cursor_excludes_new_records_even_with_backdated_timestamps(self):
        self.store.records = [self.record("a", 30, run_id="IR-a"), self.record("b", 20, run_id="IR-b"),
                              self.record("c", 10, run_id="IR-c")]
        first = self.get(limit=1).json()
        self.assertEqual(first["by_trace"][0]["trace"], {"run_id": "IR-c"})
        self.store.records.extend([self.record("late", 25, run_id="IR-late"), self.record("new", 0, run_id="IR-new")])
        second = self.get(limit=1, cursor=first["next_cursor"]).json()
        third = self.get(limit=1, cursor=second["next_cursor"]).json()
        self.assertEqual(second["by_trace"][0]["trace"], {"run_id": "IR-b"})
        self.assertEqual(third["by_trace"][0]["trace"], {"run_id": "IR-a"})
        self.assertIsNone(third["next_cursor"])
        self.assertEqual(second["summary"]["http_attempts"], 3)
        self.assertEqual(second["window"], first["window"])

    def test_call_details_are_paginated_and_never_return_raw_content(self):
        secret = "DO_NOT_RETURN_PRIVATE_CONTENT"
        self.store.records = [self.record("a", 3, prompt=secret, arguments={"api_key": secret}),
                              self.record("b", 2, provider_message=secret), self.record("c", 1)]
        before = copy.deepcopy(self.store.records)
        first = self.get("calls", trace_id="IR-one", group_by="run_id", limit=2).json()
        second = self.get("calls", trace_id="IR-one", group_by="run_id", limit=2, cursor=first["next_cursor"]).json()
        self.assertEqual([item["record_id"] for item in first["items"] + second["items"]], ["c", "b", "a"])
        self.assertEqual(first["total_records"], 3)
        self.assertIsNone(second["next_cursor"])
        output = str(first) + str(second)
        for forbidden in (secret, "prompt", "arguments", "api_key", "provider_message"):
            self.assertNotIn(forbidden, output)
        self.assertEqual(self.store.records, before)

    def test_invalid_filters_tampered_mismatched_or_expired_cursors_are_rejected(self):
        for filters in ({"hours": 0}, {"hours": 169}, {"limit": 0}, {"limit": 51},
                        {"group_by": "prompt"}, {"trace_id": "private trace with spaces"}, {"cursor": "invalid"}):
            self.assertEqual(self.get(**filters).status_code, 422, filters)
        self.store.records = [self.record("a", 2, run_id="IR-a"), self.record("b", 1, run_id="IR-b")]
        cursor = self.get(limit=1).json()["next_cursor"]
        self.assertEqual(self.get(limit=1, cursor=cursor, feature="shield").status_code, 422)
        self.assertEqual(self.get("calls", limit=1, cursor=cursor).status_code, 422)
        self.assertEqual(self.get(limit=1, cursor=cursor + "changed").status_code, 422)
        self.store.records = self.store.records[1:]
        self.assertEqual(self.get(limit=1, cursor=cursor).status_code, 422)
        self.store.records = []
        self.assertEqual(self.get(limit=1, cursor=cursor).status_code, 422)

    def test_staff_roles_are_allowed_but_customer_or_shared_cookies_cannot_read_private_traces(self):
        for role in ("viewer", "investigator", "reviewer", "admin"):
            self.staff.user["role"] = role
            self.assertEqual(self.get().status_code, 200)
        self.client.cookies.clear()
        self.client.cookies.set("tl_khach", "customer-session")
        self.client.cookies.set("tl_session", "shared-web-session")
        before = self.store.snapshots
        response = self.get()
        self.assertEqual(response.status_code, 401)
        self.assertIn("tài khoản nhân viên", response.json()["detail"])
        self.assertEqual(self.store.snapshots, before)
        self.app.state.web_security.password = ""
        self.assertEqual(self.get().status_code, 200)

    def test_empty_usage_and_missing_store_are_explicit(self):
        body = self.get().json()
        self.assertEqual(body["by_trace"], [])
        self.assertEqual(body["group_count"], 0)
        self.assertIsNone(body["next_cursor"])
        self.assertEqual(body["summary"]["http_attempts"], 0)
        self.assertIsNone(body["summary"]["http_duration_ms"]["p95"])
        del self.app.state.ai_usage_store
        response = self.get()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "Chưa có bộ ghi usage AI"})

    def test_invalid_attempt_fields_are_unknown_and_unattributed_rows_still_count(self):
        self.store.records = [self.record("invalid", run_id=None, input_tokens=-1, total_tokens=True,
                                          output_tokens="private", duration_ms=float("nan"), error_code="private error text",
                                          response_id="private provider text", finish_reason={"private": "text"})]
        body = self.get("calls").json()
        self.assertIsNone(body["summary"]["tokens"]["total_tokens"]["total"])
        self.assertEqual(body["summary"]["tokens"]["input_tokens"]["unknown_attempts"], 1)
        self.assertEqual(body["summary"]["error_codes"], {"unclassified": 1})
        self.assertEqual(body["unattributed_attempts"], 1)
        self.assertNotIn("private", str(body))

    def test_real_memory_only_usage_store_contract_needs_no_io_or_model(self):
        from app.observability.store import UsageStore

        store = UsageStore(max_records=2)
        self.addCleanup(store.close)
        store.start()
        store.record(self.record("producer-id", 1))
        self.app.state.ai_usage_store = store
        before = store.snapshot()
        response = self.get("calls", trace_id="IR-one")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["total_records"], 1)
        self.assertEqual(len(body["items"][0]["record_id"]), 32)
        self.assertEqual(body["storage"]["retained_records"], 1)
        self.assertFalse(body["storage"]["persistence_enabled"])
        self.assertEqual(store.snapshot(), before)
