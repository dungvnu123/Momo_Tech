import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app

from .fixtures import RealtimeFixture


class RealtimeMonitoringTests(RealtimeFixture):
    def http(self, *, password="", service_key=""):
        self.enterContext(patch.dict(os.environ, {
            "AI_REALTIME_ENABLED": "0", "SIM_AUTOSTART": "0", "STAFF_TEST_ENABLED": "0",
        }))
        application = create_app(
            tool_llm_client=self.client, backend_database=self.fixture.database,
            graph_database=self.graph, service_api_key=service_key, web_password=password,
        )
        return self.enterContext(TestClient(application))

    def insert_event(self, identifier, status, *, age_seconds=0, lease_seconds=None, error=None):
        self.store.run(
            "INSERT INTO ai_events(event_id,kind,source_id,app_id,occurred_at,payload,status,attempts,"
            "error_code,created_at,lease_until) VALUES (?, 'loan', ?, 'A', '2026-11-01T09:00:00', '{}', ?, 2, ?,"
            "now()-?::int*interval '1 second',now()+?::int*interval '1 second')",
            identifier, "KL" + identifier, status, error, age_seconds, lease_seconds,
        )

    def state(self):
        return {
            table: self.store.q("SELECT * FROM " + table + " ORDER BY " + order)
            for table, order in (
                ("ai_events", "event_id"), ("cases", "alert_id"), ("reports", "report_id"),
                ("khach_accounts", "phone"), ("khach_loans", "loan_id"), ("khach_transfers", "tx_id"),
            )
        }

    def test_empty_summary_has_compatible_defaults_without_side_effects(self):
        client = self.http()
        before = self.state()
        with patch("app.ai.realtime.jobs.claim", side_effect=AssertionError("Monitoring must not claim work")) as claim:
            response = client.get("/api/ai/realtime/summary")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "counts": {}, "oldest_pending_seconds": None, "running_count": 0,
            "expired_lease_count": 0, "retrying_count": 0, "failed_count": 0, "error_counts": {},
        })
        claim.assert_not_called()
        self.assertEqual(self.client.calls, [])
        self.assertEqual(self.state(), before)

    def test_summary_counts_states_errors_and_expired_running_leases_without_processing(self):
        client = self.http()
        for identifier, status, age, lease, error in (
            ("pending", "pending", 600, None, None),
            ("retry_old", "retry", 1200, None, "TimeoutError"),
            ("retry_new", "retry", 300, None, "TimeoutError"),
            ("waiting", "waiting_for_model", 900, None, None),
            ("running_live", "running", 180, 240, None),
            ("running_expired", "running", 540, -60, None),
            ("running_expired_error", "running", 660, -120, "DeepSeekAPIError"),
            ("running_without_lease", "running", 240, None, None),
            ("failed_provider", "failed", 1800, -60, "DeepSeekAPIError"),
            ("failed_lease", "failed", 720, None, "LeaseExpired"),
            ("completed", "completed", 2400, -60, None),
        ):
            self.insert_event(identifier, status, age_seconds=age, lease_seconds=lease, error=error)
        before = self.state()
        with patch("app.ai.realtime.jobs.claim", side_effect=AssertionError("Monitoring must not claim work")) as claim:
            for _ in range(2):
                response = client.get("/api/ai/realtime/summary")
                self.assertEqual(response.status_code, 200)
                summary = response.json()
                self.assertEqual(summary["counts"], {
                    "pending": 1, "retry": 2, "waiting_for_model": 1,
                    "running": 4, "failed": 2, "completed": 1,
                })
                self.assertEqual(summary["running_count"], 4)
                self.assertEqual(summary["expired_lease_count"], 2)
                self.assertEqual(summary["retrying_count"], 2)
                self.assertEqual(summary["failed_count"], 2)
                self.assertEqual(summary["error_counts"], {"TimeoutError": 2, "DeepSeekAPIError": 2, "LeaseExpired": 1})
                self.assertGreaterEqual(summary["oldest_pending_seconds"], 1200)
                self.assertLess(summary["oldest_pending_seconds"], 1210)
        claim.assert_not_called()
        self.assertEqual(self.client.calls, [])
        self.assertEqual(self.state(), before)

    def test_nonpending_queue_has_no_pending_age_and_preserves_authentication(self):
        client = self.http(password="private-monitoring-password", service_key="monitoring-test-key")
        self.insert_event("expired", "running", age_seconds=120, lease_seconds=-60)
        before = self.state()
        self.assertEqual(client.get("/api/ai/realtime/summary").status_code, 401)
        response = client.get("/api/ai/realtime/summary", headers={"X-API-Key": "monitoring-test-key"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["counts"], {"running": 1})
        self.assertIsNone(response.json()["oldest_pending_seconds"])
        self.assertEqual(response.json()["expired_lease_count"], 1)
        self.assertEqual(response.json()["error_counts"], {})
        self.assertEqual(self.client.calls, [])
        self.assertEqual(self.state(), before)
