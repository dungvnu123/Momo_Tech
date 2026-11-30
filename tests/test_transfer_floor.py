import json
import unittest

from app.backend.wallet.decisions import merge_transfer_decisions

import test_backend_integration as fixtures
from test_investigation import ScriptedClient, turn


class TransferFloorTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.BackendIntegrationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def client(self):
        model = ScriptedClient(turn("model-allow", "transfer_verdict", {
            "decision": "allow", "confidence": 0.8, "reasons": ["No model warning"], "advice": "Proceed",
        }))
        client = self.fixture.client(model)
        self.store = client.app.state.backend_tools
        self.store.run("UPDATE transfers SET amount='100000',simo_flag='False' WHERE transfer_id='CK00001'")
        self.store.run("DELETE FROM reports")
        return client

    def report(self, *, bank=None, timestamp="2026-11-01T08:15:00"):
        analysis = {"verdict": "scam", "reporter_is_victim": False,
                    "indicators": {"accounts": ["001234567890"], "phones": []}, "mode": "deepseek"}
        if bank:
            analysis["canonical_indicators"] = ["account:bank:" + bank + ":001234567890"]
        self.store.run("INSERT INTO reports VALUES ('RF',?,'0900000099','app','Test report',?)", timestamp, json.dumps(analysis))

    def check(self, client):
        response = client.post("/api/transfer/check", json={"transfer_id": "CK00001"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_simo_floor_blocks_model_allow(self):
        client = self.client()
        self.store.run("UPDATE transfers SET simo_flag='True' WHERE transfer_id='CK00001'")
        result = self.check(client)
        self.assertEqual(result["decision"], "hold")
        self.assertEqual(result["mode"], "deepseek + luật nâng mức")
        self.assertEqual(result["advice"], result["message_for_customer"])
        self.assertNotEqual(result["advice"], "Proceed")
        self.assertNotIn("đang được tạm giữ", result["advice"])
        self.assertIn("trước khi quyết định chuyển tiền", result["advice"])

    def test_exact_bank_report_floor_blocks_model_allow(self):
        client = self.client()
        self.report(bank="ACB")
        result = self.check(client)
        self.assertEqual(result["context"]["times_reported"], 1)
        self.assertEqual(result["decision"], "hold")

    def test_other_bank_and_future_reports_do_not_raise_risk(self):
        for bank, timestamp in (("VCB", "2026-11-01T08:15:00"), ("ACB", "2026-11-01T08:25:00")):
            with self.subTest(bank=bank, timestamp=timestamp):
                client = self.client()
                self.report(bank=bank, timestamp=timestamp)
                result = self.check(client)
                self.assertEqual(result["context"]["times_reported"], 0)
                self.assertEqual(result["decision"], "allow")

    def test_unscoped_report_only_warns(self):
        client = self.client()
        self.report()
        result = self.check(client)
        self.assertEqual(result["context"]["times_reported"], 0)
        self.assertEqual(result["context"]["unscoped_report_count"], 1)
        self.assertEqual(result["decision"], "warn")

    def test_missing_bank_keeps_report_match_unscoped(self):
        client = self.client()
        self.store.run("UPDATE transfers SET to_bank='' WHERE transfer_id='CK00001'")
        self.report(bank="ACB")
        result = self.check(client)
        self.assertEqual(result["context"]["times_reported"], 0)
        self.assertEqual(result["context"]["unscoped_report_count"], 1)
        self.assertEqual(result["decision"], "warn")

    def test_safe_report_does_not_raise_risk_even_when_bank_is_missing(self):
        for bank in ("ACB", ""):
            with self.subTest(recipient_bank=bank):
                client = self.client()
                self.store.run("UPDATE transfers SET to_bank=? WHERE transfer_id='CK00001'", bank)
                self.report(bank="ACB")
                row = self.store.q("SELECT analysis FROM reports WHERE report_id='RF'")[0]
                analysis = json.loads(row["analysis"])
                analysis["verdict"] = "safe"
                self.store.run("UPDATE reports SET analysis=? WHERE report_id='RF'", json.dumps(analysis))
                result = self.check(client)
                self.assertEqual(result["context"]["times_reported"], 0)
                self.assertEqual(result["context"]["unscoped_report_count"], 0)
                self.assertEqual(result["decision"], "allow")


class TransferMergeTests(unittest.TestCase):
    def test_merge_preserves_ring_floor_and_stronger_model_without_changing_inputs(self):
        rule = {"decision": "hold", "reasons": ["Recorded ring link"], "message_for_customer": "Verify recipient"}
        model = {"decision": "allow", "reasons": ["Model allowed"], "message_for_customer": "Proceed", "mode": "deepseek"}
        combined = merge_transfer_decisions(rule, model)
        self.assertEqual(combined["decision"], "hold")
        self.assertEqual(model["decision"], "allow")
        stronger = {**model, "decision": "hold", "message_for_customer": "Model warning"}
        combined = merge_transfer_decisions({**rule, "decision": "warn"}, stronger)
        self.assertEqual(combined["decision"], "hold")
        self.assertEqual(combined["message_for_customer"], "Model warning")
