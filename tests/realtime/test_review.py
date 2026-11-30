import os
import time
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.backend.staff.accounts import create_user
from app.main import create_app
from .fixtures import RealtimeFixture

PASSWORD = "mat-khau-du-dai-12"
SHARED = "mat-khau-chung-doi"


class WorkflowAndKnowledgeTests(RealtimeFixture):
    """Ghép 2 bản: vai trò xem < điều tra < duyệt < quản trị; mật khẩu chung = điều tra viên; audit theo user_id;
    phiên điều tra trỏ tới đúng phiên bản kết quả để xác minh."""

    def setUp(self):
        super().setUp()
        self.ids = {user: create_user(self.store, user, user.title(), PASSWORD, role)
                    for user, role in (("xem", "viewer"), ("dieutra", "investigator"), ("duyet", "reviewer"),
                                       ("duyet2", "reviewer"), ("quantri", "admin"))}

    def http(self, user=None, shared=False):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0", "LLM_API_KEY": ""}):
            application = create_app(backend_database=self.fixture.database, graph_database=self.graph,
                                     service_api_key="", web_password=SHARED)   # không key → thám tử luật
        client = self.enterContext(TestClient(application))
        if shared:
            self.assertEqual(client.post("/api/login", json={"password": SHARED}).status_code, 200)
        if user:   # đăng nhập nhân viên = vào luôn màn đội rủi ro
            r = client.post("/api/staff/login", json={"username": user, "password": PASSWORD})
            self.assertEqual(r.status_code, 200, r.text)
        return client

    def test_role_ladder(self):
        body = {"expected_version": 0, "status": "in_review"}
        self.assertEqual(self.http().patch("/api/cases/AL1/workflow", json=body).status_code, 401)
        viewer, investigator, shared = self.http("xem"), self.http("dieutra"), self.http(shared=True)
        self.assertEqual(viewer.patch("/api/cases/AL1/workflow", json=body).status_code, 403)
        self.assertEqual(viewer.post("/api/alerts/AL1/investigation-runs").status_code, 403)   # người xem không gọi AI
        self.assertEqual(viewer.post("/api/sim/stop").status_code, 403)
        self.assertEqual(investigator.patch("/api/cases/AL1/workflow", json=body).status_code, 200)
        self.assertEqual(shared.patch("/api/cases/AL1/workflow", json={**body, "expected_version": 1}).status_code, 200)
        review = {"status": "verified", "reason": "x", "expected_version": 0}
        for client in (investigator, shared):   # điều tra viên / mật khẩu chung KHÔNG được duyệt chỉ báo
            self.assertEqual(client.post("/api/knowledge/indicators/number:001234567890/reviews", json=review).status_code, 403)
        self.assertEqual(investigator.get("/api/audit").status_code, 403)

    def test_workflow_versioning_and_audit_by_user_id(self):
        a, b = self.http("duyet"), self.http("duyet2")
        first = a.patch("/api/cases/AL1/workflow", json={"expected_version": 0, "status": "in_review", "assignee": "dieutra"})
        self.assertEqual((first.status_code, first.json()["version"]), (200, 1))
        self.assertEqual(b.patch("/api/cases/AL1/workflow", json={"expected_version": 0, "status": "closed"}).status_code, 409)
        self.assertEqual(a.patch("/api/cases/AL1/workflow", json={"expected_version": 1, "assignee": "xem"}).status_code, 422)
        log = self.http("quantri").get("/api/audit").json()
        self.assertEqual([(r["action"], r["actor"]) for r in log], [("workflow.update", "duyet")])
        row = self.store.q("SELECT actor_id FROM audit_events")[0]
        self.assertEqual(row["actor_id"], self.ids["duyet"])

    def test_run_points_to_saved_case_version(self):
        client = self.http("dieutra")
        run_id = client.post("/api/alerts/AL1/investigation-runs").json()["run_id"]
        for _ in range(50):
            run = client.get(f"/api/investigation-runs/{run_id}").json()
            if run["status"] != "running":
                break
            time.sleep(0.1)
        saved = {r["version_id"] for r in self.store.q("SELECT version_id FROM case_versions WHERE alert_id='AL1'")}
        if run["status"] == "completed" and (run["result"] or {}).get("version_id"):
            self.assertIn(run["version_id"], saved)
        else:   # bản luật (không key) không lưu phiên bản Agent → không gắn, nhưng cũng không bịa
            self.assertIsNone(run["version_id"])

    def test_indicator_review_changes_later_lookups(self):
        reviewer = self.http("duyet")
        found = reviewer.get("/api/knowledge/indicators?q=001234567890").json()["items"]
        self.assertEqual([(i["indicator"], i["n_reports"], i["scope"]) for i in found], [("number:001234567890", 2, "unscoped")])
        customer = self.http()
        customer.post("/api/khach/login", json={"phone": "0900000001", "pin": "123456"})
        url = "/api/khach/lookup?to_id=001234567890&to_type=bank&to_bank=ACB"
        self.assertEqual(customer.get(url).json()["unscoped_report_count"], 2)
        stale = {"status": "rejected", "reason": "tin nhầm", "expected_version": 1}
        self.assertEqual(reviewer.post("/api/knowledge/indicators/number:001234567890/reviews", json=stale).status_code, 409)
        done = reviewer.post("/api/knowledge/indicators/number:001234567890/reviews", json={**stale, "expected_version": 0})
        self.assertEqual((done.status_code, done.json()["status"]), (200, "rejected"))
        self.assertEqual(customer.get(url).json()["unscoped_report_count"], 0)   # thu hồi → không còn tác động lần tra sau

    def test_staff_report_submission_is_stored_once_per_user(self):
        investigator = self.http("dieutra")
        body = {"text": "Chuyen tien vao STK 0098765432 ACB de nhan hoan tien", "app_id": "A"}
        first = investigator.post("/api/reports", json=body, headers={"Idempotency-Key": "r1"})
        again = investigator.post("/api/reports", json=body, headers={"Idempotency-Key": "r1"})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(again.json()["report_id"], first.json()["report_id"])
        other = self.http("duyet").post("/api/reports", json=body, headers={"Idempotency-Key": "r1"})   # cùng key, người khác
        self.assertNotEqual(other.json()["report_id"], first.json()["report_id"])
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM ai_events WHERE kind='report'")[0]["n"], 2)
        self.assertEqual(self.http("xem").post("/api/reports", json=body).status_code, 403)

    def test_verified_indicator_warns_exposed_customers_once(self):
        from app.security import vntime_now
        now = vntime_now().isoformat(timespec="seconds")
        self.store.run("INSERT INTO khach_transfers(phone,ts,to_type,to_id,to_bank,to_name,amount,note,decision,reasons,status) "
                       "VALUES ('0900000001',?,'bank','001234567890','ACB','X',100000,'','allow','[]','done')", now)
        self.store.run("INSERT INTO khach_accounts(phone,app_id,display_name,pin_salt,pin_hash,balance) "
                       "VALUES ('0900000009','Z','KHONG LIEN QUAN','x','x',0)")
        reviewer = self.http("duyet")
        url = "/api/knowledge/indicators/number:001234567890/reviews"
        first = reviewer.post(url, json={"status": "verified", "reason": "đã đối chiếu", "expected_version": 0}).json()
        self.assertEqual(first["warned_customers"], 1)
        reviewer.post(url, json={"status": "unverified", "reason": "xét lại", "expected_version": 1})
        again = reviewer.post(url, json={"status": "verified", "reason": "chắc chắn", "expected_version": 2}).json()
        self.assertEqual(again["warned_customers"], 0)   # không gửi trùng
        inbox = self.store.q("SELECT phone, kind FROM khach_inbox WHERE body LIKE '%CANH BAO%'")
        self.assertEqual([(r["phone"], r["kind"]) for r in inbox], [("0900000001", "official")])
