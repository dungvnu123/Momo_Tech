import os
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.backend.staff.accounts import create_user
from app.main import create_app
from .fixtures import RealtimeFixture

PASSWORD = "mat-khau-du-dai-12"


class WorkflowAndKnowledgeTests(RealtimeFixture):
    """Trạng thái/phân công vụ việc có version + audit, kho chỉ báo có trạng thái, gửi báo tin — ghi bằng phiên NHÂN VIÊN."""

    def setUp(self):
        super().setUp()
        for user, role in (("xem", "viewer"), ("duyet", "reviewer"), ("duyet2", "reviewer"), ("quantri", "admin")):
            create_user(self.store, user, user.title(), PASSWORD, role)

    def http(self, user=None):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0", "LLM_API_KEY": ""}):
            application = create_app(backend_database=self.fixture.database, graph_database=self.graph,
                                     service_api_key="", web_password="")
        client = self.enterContext(TestClient(application))
        if user:
            r = client.post("/api/staff/login", json={"username": user, "password": PASSWORD})
            self.assertEqual(r.status_code, 200, r.text)
        return client

    def test_writes_need_staff_session_and_reviewer_role(self):
        anonymous, viewer = self.http(), self.http("xem")
        self.assertEqual(anonymous.get("/api/cases/AL1/workflow").status_code, 200)   # xem: phiên đội rủi ro là đủ
        body = {"expected_version": 0, "status": "closed"}
        self.assertEqual(anonymous.patch("/api/cases/AL1/workflow", json=body).status_code, 401)
        self.assertEqual(viewer.patch("/api/cases/AL1/workflow", json=body).status_code, 403)
        self.assertEqual(viewer.post("/api/reports", json={"text": "Chuyen tien gap vao STK 0098765432"}).status_code, 403)
        self.assertEqual(self.http("duyet").get("/api/audit").status_code, 403)   # audit chỉ quản trị

    def test_workflow_versioning_and_audit(self):
        a, b = self.http("duyet"), self.http("duyet2")
        first = a.patch("/api/cases/AL1/workflow", json={"expected_version": 0, "status": "in_review", "assignee": "duyet2",
                                                        "reason": "nhận vụ"})
        self.assertEqual((first.status_code, first.json()["version"]), (200, 1))
        self.assertEqual(b.patch("/api/cases/AL1/workflow", json={"expected_version": 0, "status": "closed"}).status_code, 409)
        self.assertEqual(a.patch("/api/cases/AL1/workflow", json={"expected_version": 1, "assignee": "xem"}).status_code, 422)
        self.assertEqual([u["username"] for u in a.get("/api/assignees").json()], ["quantri", "duyet", "duyet2"])
        log = self.http("quantri").get("/api/audit").json()
        self.assertEqual([(r["action"], r["actor"]) for r in log], [("workflow.update", "duyet")])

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

    def test_staff_report_submission_is_stored_once_and_queued_when_linked(self):
        reviewer = self.http("duyet")
        body = {"text": "Chuyen tien vao STK 0098765432 ACB de nhan hoan tien", "app_id": "A"}
        first = reviewer.post("/api/reports", json=body, headers={"Idempotency-Key": "r1"})
        again = reviewer.post("/api/reports", json=body, headers={"Idempotency-Key": "r1"})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(again.json()["report_id"], first.json()["report_id"])
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM ai_events WHERE kind='report'")[0]["n"], 1)
        loose = reviewer.post("/api/reports", json={"text": "Tin nhan la doi chuyen tien gap"}).json()
        self.assertIsNone(loose["event_id"])   # chưa gắn hồ sơ → chỉ lưu nguồn, không kích hoạt AI
