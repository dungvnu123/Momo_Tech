import json
import os
import time
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.backend.staff.accounts import create_user
from app.backend.knowledge.recipients import recipient_reports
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

    def test_staff_unresolved_receivers_stay_on_each_report_even_when_ai_fails(self):
        investigator = self.http("dieutra")
        number = "001234567890"
        receiver = {"kind": "bank_account", "raw": number, "number": number}
        first_text = f"Chuyển tiền vào số tài khoản {number} để xác minh."
        self.store.run("INSERT INTO ring_accounts VALUES ('bank', 'ACB', ?, 'C1', 'suspicious', 2)", number)
        with patch("app.backend.integration.BackendAI.analyze_report", side_effect=TimeoutError):
            preview = investigator.post("/api/shield/analyze", json={"text": first_text}).json()
            self.assertEqual(preview["unresolved_receivers"], [receiver])
            self.assertEqual((preview["graph_memory"], preview["times_reported"]), ([], 0))
            for key, text in (("one", first_text), ("two", f"Họ yêu cầu nộp vào STK {number}.")):
                response = investigator.post("/api/reports", json={"text": text}, headers={"Idempotency-Key": key})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["unresolved_receivers"], [receiver])
                replay = investigator.post("/api/reports", json={"text": text}, headers={"Idempotency-Key": key})
                self.assertEqual(replay.json(), response.json())
        saved = self.store.q("SELECT raw_text, analysis FROM reports WHERE report_id LIKE 'TBN%'")
        self.assertEqual(len(saved), 2)
        for row in saved:
            analysis = json.loads(row["analysis"])
            self.assertIn(number, row["raw_text"])
            self.assertEqual(analysis["mode"], "rules_fallback")
            self.assertEqual(analysis["unresolved_receivers"], [receiver])
            self.assertNotIn(number, analysis["indicators"]["accounts"] + analysis["indicators"]["phones"])

    def test_shield_memory_requires_the_named_bank_for_report_and_ring_hits(self):
        investigator = self.http("dieutra")
        number = "980111222333"
        self.store.run("INSERT INTO ring_accounts VALUES ('bank','VCB',?,'C1','suspicious',2)", number)
        self.store.run("INSERT INTO simo_list VALUES ('bank','VCB',?)", number)
        saved = investigator.post("/api/reports", json={"text": f"Chuyển vào STK {number} VCB để xác minh hồ sơ."})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertIn(saved.json()["verdict"], {"suspicious", "scam"})
        for bank, hits in (("ACB", 0), ("VCB", 1)):
            text = f"Chuyển vào STK {number} {bank}."
            response = investigator.post("/api/shield/analyze", json={"text": text})
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertEqual((len(result["graph_memory"]), result["times_reported"]), (hits, hits))
            self.assertEqual(recipient_reports(self.store, "bank", bank, number, "9999"), (hits, 0))
            self.assertEqual(self.store.reports_mentioning([f"account:bank:{bank}:{number}"])["n"], hits)
            if hits:
                self.assertEqual(result["graph_memory"][0]["recipient_label"], f"VCB {number}")
                self.assertEqual(len(result["graph_memory"][0]["labels"]), 2)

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
        inbox = self.store.q("SELECT phone, kind, body FROM khach_inbox WHERE body LIKE '%CANH BAO%'")
        self.assertEqual([(r["phone"], r["kind"]) for r in inbox], [("0900000001", "official")])
        self.assertIn("xác minh tin báo về dãy số", inbox[0]["body"])
        customer = self.http()
        customer.post("/api/khach/login", json={"phone": "0900000001", "pin": "123456"})
        lookup = customer.get("/api/khach/lookup?to_id=001234567890&to_bank=VCB").json()
        self.assertEqual(lookup["exact_report_count"], 0)
        self.assertTrue(any("đối chiếu ngân hàng" in label for label in lookup["labels"]))
        self.assertFalse(any("là tài khoản lừa đảo" in label for label in lookup["labels"]))
