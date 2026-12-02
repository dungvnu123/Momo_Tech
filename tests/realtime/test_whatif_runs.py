import asyncio
import json
import os
import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.backend.integration import BackendAI
from app.backend.staff.accounts import create_user
from app.main import create_app
from .fixtures import RealtimeFixture


class WhatIfRunTests(RealtimeFixture):
    def setUp(self):
        super().setUp()
        self.store.run("ALTER TABLE apps ADD COLUMN ip TEXT")
        self.store.run("UPDATE apps SET ip='198.51.100.23', ip_type='vpn'")
        self.store.run("UPDATE alerts SET signals='[\"ekyc\",\"ip_block\"]', kind='cluster', n_reports=0")
        self.base = {"mode": "deepseek", "status": "completed", "application_assessments": [
            {"app_id": "A", "role": "suspected_participant"}], "summary": "original"}
        self.store.run("INSERT INTO case_versions(version_id,alert_id,run_key,body) VALUES ('V1','AL1','base',?)", json.dumps(self.base))

    def http(self, password=""):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0", "LLM_API_KEY": "", "THIENLA_BEHIND_PROXY": ""}):
            app = create_app(backend_database=self.fixture.database, graph_database=self.graph,
                             service_api_key="", web_password=password, web_secret="what-if-test-secret")
        return self.enterContext(TestClient(app))

    def original(self):
        return {name: self.store.q("SELECT * FROM " + name + " ORDER BY 1")
                for name in ("alerts", "cases", "case_versions", "ai_case_recipients", "case_reviews")}

    def finish(self, client, rid):
        for _ in range(80):
            run = client.get("/api/investigation-runs/" + rid).json()
            if run["status"] != "running":
                return run
            time.sleep(0.025)
        self.fail("what-if run did not finish")

    def test_rule_run_pins_version_streams_and_preserves_original_records(self):
        client = self.http()
        before = self.original()
        response = client.post("/api/alerts/AL1/what-if-runs", json={"drop": "ip"})
        self.assertEqual(response.status_code, 202, response.text)
        created = response.json()
        self.assertEqual((created["kind"], created["drop"], created["base_version_id"]), ("what_if", "ip", "V1"))
        run = self.finish(client, created["run_id"])
        self.assertEqual((run["status"], run["mode"]), ("completed", "rule"))
        self.assertEqual(run["result"]["application_comparisons"][0]["before_role"], "suspected_participant")
        self.assertIsNone(run["version_id"])
        self.assertEqual(self.original(), before)
        events = client.get(created["events_url"])
        self.assertIn('"type": "case"', events.text)
        self.assertIn("event: end", events.text)
        self.assertEqual(client.get("/api/alerts/AL1/investigation-runs").json(), [])
        snapshot = json.loads(self.store.q("SELECT input_snapshot FROM investigation_runs WHERE run_id=?", created["run_id"])[0]["input_snapshot"])
        self.assertEqual(snapshot["alert"]["ts"], created["as_of"])

    def test_what_if_deduplicates_its_own_runs_and_does_not_attach_to_normal_run(self):
        async def delayed(adapter, alert, whatif, base_case=None, base_version_id=None):
            await asyncio.sleep(0.2)
            yield {"type": "case", "case": {"status": "completed", "mode": "rule"}}

        client = self.http()
        self.store.run("INSERT INTO investigation_runs(run_id,alert_id,status) VALUES ('NORMAL','AL1','running')")
        with patch.object(BackendAI, "explain_what_if", delayed):
            first = client.post("/api/alerts/AL1/what-if-runs", json={"drop": "ip"})
            second = client.post("/api/alerts/AL1/what-if-runs", json={"drop": "ip"})
            self.assertEqual((first.status_code, second.status_code), (202, 200))
            self.assertEqual(first.json()["run_id"], second.json()["run_id"])
            self.assertNotEqual(first.json()["run_id"], "NORMAL")
            self.finish(client, first.json()["run_id"])

    def test_rejects_unsupported_family_missing_ip_and_insufficient_role(self):
        client = self.http(password="shared-password")
        self.assertEqual(client.post("/api/alerts/AL1/what-if-runs", json={"drop": "ip"}).status_code, 401)
        password = "WhatIf-Viewer-Password-123"
        create_user(self.store, "viewer", "Viewer", password, "viewer")
        client.post("/api/staff/login", json={"username": "viewer", "password": password})
        self.assertEqual(client.post("/api/alerts/AL1/what-if-runs", json={"drop": "ip"}).status_code, 403)
        local = self.http()
        self.assertEqual(local.post("/api/alerts/AL1/what-if-runs", json={"drop": "device"}).status_code, 422)
        self.store.run("UPDATE alerts SET signals='[\"ekyc\"]' WHERE alert_id='AL1'")
        self.assertEqual(local.post("/api/alerts/AL1/what-if-runs", json={"drop": "ip"}).status_code, 409)

    def test_new_base_version_does_not_reuse_or_change_running_comparison(self):
        async def delayed(adapter, alert, whatif, base_case=None, base_version_id=None):
            from app.backend.mock_ai.whatif import explain_what_if
            await asyncio.sleep(0.25)
            yield {"type": "case", "case": await explain_what_if(whatif, base_case)}

        client = self.http()
        with patch.object(BackendAI, "explain_what_if", delayed):
            first = client.post("/api/alerts/AL1/what-if-runs", json={"drop": "ip"}).json()
            updated = {"application_assessments": [{"app_id": "A", "role": "possible_victim"}]}
            self.store.run("INSERT INTO case_versions(version_id,alert_id,run_key,body) VALUES ('V2','AL1','new',?)", json.dumps(updated))
            second = client.post("/api/alerts/AL1/what-if-runs", json={"drop": "ip"}).json()
            self.assertNotEqual(first["run_id"], second["run_id"])
            self.assertEqual((first["base_version_id"], second["base_version_id"]), ("V1", "V2"))
            old_run, new_run = self.finish(client, first["run_id"]), self.finish(client, second["run_id"])
        self.assertEqual(old_run["result"]["application_comparisons"][0]["before_role"], "suspected_participant")
        self.assertEqual(new_run["result"]["application_comparisons"][0]["before_role"], "possible_victim")

    def test_expensive_run_endpoint_has_its_own_rate_limit(self):
        client = self.http()
        for _ in range(12):
            self.assertEqual(client.post("/api/alerts/AL1/what-if-runs", json={"drop": "device"}).status_code, 422)
        self.assertEqual(client.post("/api/alerts/AL1/what-if-runs", json={"drop": "device"}).status_code, 429)
