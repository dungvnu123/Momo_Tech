import os
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.backend import staff
from app.main import create_app
from app.security import make_token
from app.security.sessions import token_actor
from .fixtures import RealtimeFixture


class ReviewAndKnowledgeTests(RealtimeFixture):
    """Đợt 3: tài khoản + vai trò, vụ việc có version, review bất biến có actor, audit, kho chỉ báo có trạng thái."""

    def setUp(self):
        super().setUp()
        for user, role in (("xem", "viewer"), ("dieutra", "investigator"), ("duyet", "reviewer")):
            staff.upsert(self.store, user, user.title(), role, "mat-khau-" + user)

    def login(self, user=None):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0", "LLM_API_KEY": ""}):
            application = create_app(backend_database=self.fixture.database, graph_database=self.graph,
                                     service_api_key="", web_password="mat-khau-chung")
        client = self.enterContext(TestClient(application))
        if user:
            r = client.post("/api/login", json={"username": user, "password": "mat-khau-" + user})
            self.assertEqual(r.status_code, 200, r.text)
        return client

    def test_token_carries_signed_role(self):
        token = make_token(secret=b"k", user="xem", role="viewer")
        self.assertEqual(token_actor(token, secret=b"k"), {"user": "xem", "role": "viewer"})
        forged = token.replace(".viewer.", ".admin.")   # tự nâng quyền bằng cách sửa cookie → chữ ký sai
        self.assertIsNone(token_actor(forged, secret=b"k"))

    def test_roles_are_enforced_by_backend(self):
        self.assertEqual(self.login().post("/api/login", json={"username": "xem", "password": "sai"}).status_code, 401)
        viewer = self.login("xem")
        self.assertEqual(viewer.get("/api/me").json()["role"], "viewer")
        self.assertEqual(viewer.get("/api/cases/AL1/workflow").status_code, 200)
        self.assertEqual(viewer.post("/api/alerts/AL1/investigation-runs").status_code, 403)
        self.assertEqual(viewer.patch("/api/cases/AL1/workflow", json={"expected_version": 0, "status": "closed"}).status_code, 403)
        self.assertEqual(viewer.post("/api/cases/AL1/reviews", json={"decision": "false_positive", "reason": "x"}).status_code, 403)
        investigator = self.login("dieutra")
        self.assertEqual(investigator.post("/api/cases/AL1/reviews",
                                           json={"decision": "false_positive", "reason": "x"}).status_code, 403)

    def test_workflow_versioning_reviews_and_audit(self):
        investigator, reviewer = self.login("dieutra"), self.login("duyet")
        first = investigator.patch("/api/cases/AL1/workflow",
                                   json={"expected_version": 0, "status": "in_review", "assignee": "duyet", "reason": "nhận vụ"})
        self.assertEqual((first.status_code, first.json()["version"]), (200, 1))
        stale = reviewer.patch("/api/cases/AL1/workflow", json={"expected_version": 0, "status": "closed"})
        self.assertEqual(stale.status_code, 409)   # người thứ 2 đang nhìn bản cũ → không ghi đè âm thầm
        self.assertEqual(investigator.patch("/api/cases/AL1/workflow",
                                            json={"expected_version": 1, "assignee": "khong-ton-tai"}).status_code, 422)
        review = reviewer.post("/api/cases/AL1/reviews", json={"decision": "needs_information", "reason": "thiếu sao kê",
                                                              "evidence_ids": ["transfers:CK00001"]})
        self.assertEqual(review.status_code, 200, review.text)
        self.assertEqual((review.json()["actor"], review.json()["role"]), ("duyet", "reviewer"))
        self.assertEqual(reviewer.post("/api/cases/AL1/reviews",
                                       json={"decision": "confirmed_risk", "reason": "x", "run_id": "IRkhac"}).status_code, 422)
        self.store.run("INSERT OR REPLACE INTO cases VALUES ('AL1','C1','fraud_ring','[]','[]','{}')")   # AI chạy lại
        self.assertEqual(len(reviewer.get("/api/cases/AL1/reviews").json()), 1)   # review của người không bị xoá
        actions = [r["action"] for r in self.login().post("/api/login", json={"password": "mat-khau-chung"}) and
                   self.store.q("SELECT action, actor FROM audit_events ORDER BY id")]
        self.assertEqual(actions, ["workflow.update", "review.add"])

    def test_indicator_review_changes_later_lookups(self):
        reviewer = self.login("duyet")
        found = reviewer.get("/api/knowledge/indicators?q=001234567890").json()["items"]
        self.assertEqual([(i["indicator"], i["n_reports"], i["scope"]) for i in found], [("number:001234567890", 2, "unscoped")])
        customer = self.login()
        customer.post("/api/khach/login", json={"phone": "0900000001", "pin": "123456"})
        url = "/api/khach/lookup?to_id=001234567890&to_type=bank&to_bank=ACB"
        self.assertEqual(customer.get(url).json()["unscoped_report_count"], 2)
        self.assertEqual(reviewer.post("/api/knowledge/indicators/number:001234567890/reviews",
                                       json={"status": "rejected", "reason": "tin nhầm", "expected_version": 1}).status_code, 409)
        done = reviewer.post("/api/knowledge/indicators/number:001234567890/reviews",
                             json={"status": "rejected", "reason": "tin nhầm", "expected_version": 0})
        self.assertEqual((done.status_code, done.json()["status"]), (200, "rejected"))
        self.assertEqual(customer.get(url).json()["unscoped_report_count"], 0)   # thu hồi → không còn tác động lần tra sau
        self.assertEqual(self.login("dieutra").post("/api/knowledge/indicators/number:001234567890/reviews",
                                                    json={"status": "verified", "reason": "x", "expected_version": 1}).status_code, 403)

    def test_staff_report_submission_is_stored_once_and_queued_when_linked(self):
        investigator = self.login("dieutra")
        body = {"text": "Chuyen tien vao STK 0098765432 ACB de nhan hoan tien", "app_id": "A"}
        first = investigator.post("/api/reports", json=body, headers={"Idempotency-Key": "r1"})
        again = investigator.post("/api/reports", json=body, headers={"Idempotency-Key": "r1"})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(again.json()["report_id"], first.json()["report_id"])
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM ai_events WHERE kind='report'")[0]["n"], 1)
        loose = investigator.post("/api/reports", json={"text": "Tin nhan la doi chuyen tien gap"}).json()
        self.assertIsNone(loose["event_id"])   # chưa gắn hồ sơ → chỉ lưu nguồn, không kích hoạt AI
        self.assertEqual(self.login("xem").post("/api/reports", json=body).status_code, 403)
