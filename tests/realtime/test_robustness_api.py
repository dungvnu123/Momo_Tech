# path: tests/realtime/test_robustness_api.py
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app
from .fixtures import RealtimeFixture

SHARED = "mat-khau-chung-doi"


class RobustnessApiTests(RealtimeFixture):
    """Kiểm tra giả thuyết: API chỉ đọc, cần đăng nhập, không làm đổi cảnh báo/kết luận gốc."""

    def setUp(self):
        super().setUp()
        insert = "INSERT INTO alerts(alert_id,cid,ts,app_ids,signals,n_pending,kind,n_reports) VALUES (?,?,?,?,?,?,?,?)"
        self.store.run(insert, "ALIP", "C9", "2026-11-01T09:00:00", '["A"]', '["ekyc", "ip_block"]', 0, "cluster", 0)
        self.store.run(insert, "ALTX", None, "2026-11-01T09:00:00", '["A"]', '["simo"]', 0, "transfer", 0)

    def http(self, login=True):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0", "LLM_API_KEY": ""}):
            application = create_app(backend_database=self.fixture.database, graph_database=self.graph,
                                     service_api_key="", web_password=SHARED)
        client = self.enterContext(TestClient(application))
        if login:
            self.assertEqual(client.post("/api/login", json={"password": SHARED}).status_code, 200)
        return client

    def snapshot(self):
        return (self.store.q("SELECT * FROM alerts ORDER BY alert_id"),
                self.store.q("SELECT COUNT(*) n FROM cases")[0]["n"])

    def test_requires_login(self):
        client = self.http(login=False)
        self.assertEqual(client.get("/api/alerts/ALIP/robustness").status_code, 401)
        self.assertEqual(client.get("/api/alerts/ALIP/what-if?drop=ip").status_code, 401)

    def test_ip_only_alert_is_fragile_and_loses_basis(self):
        client, before = self.http(), self.snapshot()
        rob = client.get("/api/alerts/ALIP/robustness").json()
        self.assertEqual(rob["label"], "fragile")
        self.assertIn("ip", rob["critical"])
        out = client.get("/api/alerts/ALIP/what-if?drop=ip").json()
        self.assertEqual((out["before"]["decision"], out["after"]["decision"]), ("investigate", "skip"))
        self.assertEqual(out["removed_signals"], ["ip_block"])
        self.assertTrue(out["questions"])
        self.assertEqual(self.snapshot(), before)   # bản thử: không ghi gì

    def test_list_carries_robustness_label(self):
        items = {i["alert_id"]: i for i in self.http().get("/api/alerts?latest=false").json()["items"]}
        self.assertEqual(items["ALIP"]["robustness"], "fragile")
        self.assertIsNone(items["ALTX"]["robustness"])

    def test_rejects_unsupported_family_and_non_cluster_alert(self):
        client = self.http()
        self.assertEqual(client.get("/api/alerts/ALIP/what-if?drop=rpt").status_code, 422)
        self.assertEqual(client.get("/api/alerts/ALTX/what-if?drop=ip").status_code, 409)
        self.assertEqual(client.get("/api/alerts/NOPE/robustness").status_code, 404)

    def test_what_if_endpoint_preserves_report_bridge_between_recipients(self):
        original = self.store.apps(["A"])[0]
        for identifier in ("B", "C"):
            row = {**original, "app_id": identifier, "phone": "090000000" + ("2" if identifier == "B" else "3")}
            self.store.run("INSERT INTO apps (" + ",".join(row) + ") VALUES (" + ",".join("?" for _ in row) + ")", *row.values())
        self.store.run("UPDATE alerts SET app_ids='[\"A\",\"B\",\"C\"]',n_reports=1 WHERE alert_id='ALIP'")
        keys = {("ip", "x"): {"A", "B", "C"}, ("rcv", "recipient_1"): {"A"}, ("rcv", "recipient_2"): {"B"}}
        reported = {"TB1": {"rcv:recipient_1", "rcv:recipient_2"}}
        client, before = self.http(), self.snapshot()
        with patch("app.backend.evidence.links.alert_links", return_value=([], keys, reported, {})):
            response = client.get("/api/alerts/ALIP/what-if?drop=ip")
        self.assertEqual(response.status_code, 200, response.text)
        out = response.json()
        self.assertEqual(out["groups_after"], [{"app_ids": ["A", "B"], "links": ["Nơi nhận tiền", "Tin báo"]}])
        self.assertEqual(out["detached"], ["C"])
        self.assertEqual(self.snapshot(), before)
