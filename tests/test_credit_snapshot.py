from app.backend.agent_tools import BackendAgentTools
from app.backend.evidence.credit import credit_profile
from app.ai.realtime.features import summarize
from realtime.fixtures import RealtimeFixture


class CreditSnapshotTests(RealtimeFixture):
    def setUp(self):
        super().setUp()
        self.store.db.executescript("""
            CREATE TABLE ekyc_sessions(app_id TEXT,attempt_no TEXT,ts TEXT,result TEXT,liveness_score TEXT,is_rooted_or_hooked TEXT);
            CREATE TABLE schedule(app_id TEXT,term_no TEXT,due_date TEXT,total_due TEXT);
            CREATE TABLE repayments(payment_id TEXT,app_id TEXT,term_no TEXT,paid_at TEXT,amount TEXT);
        """)
        self.alert = self.store.alert("AL1")

    def profile(self, alert=None):
        return credit_profile(BackendAgentTools(self.store, alert or self.alert), ["A"])

    def test_partial_payments_and_future_payments_preserve_arrears_at_cutoff(self):
        self.store.run("INSERT INTO schedule VALUES ('A','1','2026-10-25','1000')")
        self.store.run("INSERT INTO repayments VALUES ('P1','A','1','2026-10-26T08:00:00','300')")
        self.store.run("INSERT INTO repayments VALUES ('P2','A','1','2026-11-01T08:00:00','200')")
        self.store.run("INSERT INTO repayments VALUES ('P3','A','1','2026-11-02T08:00:00','500')")
        current = self.profile()
        self.assertEqual(current["median_dpd"], 7)
        self.assertNotIn("repayments:P3", current["credit_profiles"][0]["source_refs"])
        later = self.profile({**self.alert, "ts": "2026-11-03T09:00:00"})
        self.assertEqual(later["median_dpd"], 0)

    def test_future_ekyc_and_cumulative_app_fields_do_not_leak_into_snapshot(self):
        self.store.run(
            "INSERT INTO ekyc_sessions VALUES ('A','1','2026-11-01T08:00:00','PASS','0.95','False')"
        )
        self.store.run(
            "INSERT INTO ekyc_sessions VALUES ('A','2','2026-11-01T10:00:00','FAIL','0.2','True')"
        )
        self.store.run("UPDATE apps SET is_rooted_or_hooked='True'")
        result = self.profile()
        self.assertEqual(result["suspicious_ekyc_ratio"], 0)
        self.assertEqual(result["credit_profiles"][0]["ekyc_attempts_observed"], 1)
        self.assertEqual(result["credit_profiles"][0]["source_refs"], ["ekyc_sessions:A:1"])

    def test_missing_data_and_invalid_payment_amount_remain_unknown(self):
        empty = self.profile()
        self.assertIsNone(empty["median_dpd"])
        self.assertIsNone(empty["suspicious_ekyc_ratio"])
        self.store.run("INSERT INTO schedule VALUES ('A','1','2026-10-25','1000')")
        self.store.run("INSERT INTO repayments VALUES ('P1','A','1','2026-10-26T08:00:00','bad')")
        self.assertIsNone(self.profile()["median_dpd"])

    def test_new_loan_does_not_reuse_legacy_repayment_schedule(self):
        self.store.run("INSERT INTO schedule VALUES ('A','1','2026-10-25','1000')")
        self.loan(at="2026-11-01T08:50:00")
        result = self.profile()
        self.assertIsNone(result["median_dpd"])
        self.assertIn("khoản vay trực tiếp", result["credit_profiles"][0]["limitations"][0])

    def test_timezone_cutoff_tool_scope_and_privacy(self):
        self.store.run(
            "INSERT INTO ekyc_sessions VALUES ('A','1','2026-11-01T08:00:00','PASS','0.95','False')"
        )
        tools = BackendAgentTools(self.store, {**self.alert, "ts": "2026-11-01T02:00:00+00:00"})
        data = tools.call("credit_profile", {})["data"]
        self.assertEqual(data["suspicious_ekyc_ratio"], 0)
        self.assertFalse(tools.call("credit_profile", {"app_ids": ["OUTSIDE"]})["ok"])
        self.assertNotIn("PRIVATE", str(data))
        self.assertNotIn("0900000001", str(data))

    def test_triage_receives_measured_features_and_coverage(self):
        self.store.run(
            "INSERT INTO ekyc_sessions VALUES ('A','1','2026-11-01T08:00:00','FAIL','0.7','False')"
        )
        self.store.run("INSERT INTO schedule VALUES ('A','1','2026-10-25','1000')")
        summary, relevant = summarize(self.store, self.alert)
        self.assertTrue(relevant)
        self.assertEqual(summary.suspicious_ekyc_ratio, 1)
        self.assertEqual(summary.median_dpd, 7)
        self.assertEqual(summary.credit_coverage.dpd_known, 1)

    def test_malformed_timestamp_and_duplicate_payment_do_not_look_safe(self):
        self.store.run("INSERT INTO ekyc_sessions VALUES ('A','1',NULL,'PASS','0.95','False')")
        self.store.run("INSERT INTO schedule VALUES ('A','1','2026-10-25','1000')")
        self.store.run("INSERT INTO repayments VALUES ('P1','A','1','2026-10-26T08:00:00','500')")
        self.store.run("INSERT INTO repayments VALUES ('P1','A','1','2026-10-26T08:00:00','500')")
        result = self.profile()
        self.assertIsNone(result["median_dpd"])
        self.assertIsNone(result["suspicious_ekyc_ratio"])
