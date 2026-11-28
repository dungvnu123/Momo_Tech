import os
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.backend.staff.accounts import authenticate, create_user
from app.backend.staff.bootstrap import bootstrap_test_reviewer
from app.main import create_app
from realtime.fixtures import RealtimeFixture

PASSWORD = "Bootstrap-Test-2026!"
CONFIGURATION = {
    "STAFF_TEST_ENABLED": "1",
    "STAFF_TEST_USERNAME": "reviewer_test",
    "STAFF_TEST_PASSWORD": PASSWORD,
    "AI_REALTIME_ENABLED": "0",
}


class StaffBootstrapTests(RealtimeFixture):
    def test_disabled_by_default_and_missing_password_does_not_create_user(self):
        self.assertIsNone(bootstrap_test_reviewer(self.store, {}))
        with self.assertRaisesRegex(ValueError, "STAFF_TEST_PASSWORD"):
            bootstrap_test_reviewer(self.store, {"STAFF_TEST_ENABLED": "1"})
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM staff_users")[0]["n"], 0)

    def test_startup_creates_reviewer_who_can_log_in_and_open_workspace(self):
        with patch.dict(os.environ, CONFIGURATION):
            application = create_app(
                backend_database=self.fixture.database,
                graph_database=self.graph,
                tool_llm_client=self.client,
                service_api_key="",
                web_password="risk-password",
            )
            with TestClient(application) as client:
                response = client.post(
                    "/api/staff/login", json={"username": "reviewer_test", "password": PASSWORD}
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["user"]["role"], "reviewer")
                self.assertEqual(client.get("/api/cases/review-queue").status_code, 200)
                self.assertNotIn(PASSWORD, client.get("/api/me").text)

    def test_repeated_startup_keeps_identity_password_hash_and_session_version(self):
        first_id = bootstrap_test_reviewer(self.store, CONFIGURATION)
        before = self.store.q("SELECT * FROM staff_users WHERE user_id=?", first_id)[0]
        self.assertEqual(bootstrap_test_reviewer(self.store, CONFIGURATION), first_id)
        self.assertEqual(
            self.store.q("SELECT * FROM staff_users WHERE user_id=?", first_id)[0], before
        )
        self.assertEqual(authenticate(self.store, "reviewer_test", PASSWORD)["user_id"], first_id)

    def test_existing_account_is_not_overwritten_or_reactivated(self):
        for role, active in (("admin", True), ("reviewer", False), ("reviewer", True)):
            with self.subTest(role=role, active=active):
                self.store.run("DELETE FROM staff_users")
                user_id = create_user(
                    self.store, "reviewer_test", "Existing staff", "Original-Password-2026!", role
                )
                self.store.run("UPDATE staff_users SET active=? WHERE user_id=?", active, user_id)
                before = self.store.q("SELECT * FROM staff_users WHERE user_id=?", user_id)[0]
                with self.assertRaises(ValueError):
                    bootstrap_test_reviewer(self.store, CONFIGURATION)
                self.assertEqual(
                    self.store.q("SELECT * FROM staff_users WHERE user_id=?", user_id)[0], before
                )
        with self.assertRaises(HTTPException):
            authenticate(self.store, "reviewer_test", PASSWORD)
