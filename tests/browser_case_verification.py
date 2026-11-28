"""Run explicitly: uv run python tests/browser_case_verification.py (requires TEST_DATABASE_URL)."""

import json
import os
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
assert os.environ.get("TEST_DATABASE_URL"), "Set a dedicated TEST_DATABASE_URL before browser tests"
assert urlsplit(os.environ["TEST_DATABASE_URL"]).path.endswith("_test"), (
    "Browser database must end in _test"
)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
for key in (
    "LLM_API_KEY",
    "THIENLA_PASSWORD",
    "APP_API_KEY",
    "DEMO_AUTOFILL",
    "SIM_AUTOSTART",
    "THIENLA_BEHIND_PROXY",
):
    os.environ[key] = ""
os.environ["AI_REALTIME_ENABLED"] = "0"

import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.backend.agent_tools import BackendAgentTools
from app.backend.cases.repository import persist_case
from app.backend.staff.accounts import create_user
from app.main import create_app
from realtime.fixtures import RealtimeFixture


def run():
    fixture = RealtimeFixture()
    fixture.setUp()
    server = thread = None
    try:
        store = fixture.store
        store.run("ALTER TABLE apps ADD COLUMN status TEXT DEFAULT 'DISBURSED'")
        store.run(
            "UPDATE alerts SET day='2026-11-01',kind='cluster',title='Verification test',reason='Source linked',"
            "severity='cao',priority=20,confidence=0.5,size=1,n_reports=1"
        )
        password = "Browser-Test-Password-123!"
        create_user(store, "reviewer", "Test Reviewer", password)
        create_user(store, "viewer", "Test Viewer", password, "viewer")
        alert = store.alert("AL1")
        case = {
            "verdict": "inconclusive",
            "confidence": 0.4,
            "members": [],
            "victims": [],
            "summary": "First result <img src=x onerror=alert(1)>",
            "mode": "gemini",
            "status": "completed",
            "run_id": "first",
            "evidence": [],
            "actions": ["Check sources"],
            "benign_explanation": "An ordinary payment is possible",
            "tool_steps": [],
        }
        persist_case(store, alert, case)
        latest = {
            **case,
            "run_id": "second",
            "summary": "Latest Agent result",
            "assessment_coverage": {
                "assessed": 0,
                "scope_size": 1,
                "passes_attempted": 1,
                "max_passes": 3,
                "stop_reason": "pass_limit",
                "scope_truncated": False,
            },
        }
        persist_case(store, alert, latest)
        application = create_app(
            tool_llm_client=fixture.client,
            backend_database=fixture.fixture.database,
            graph_database=fixture.graph,
            service_api_key="",
            web_password="risk-test-only",
            web_secret="browser-test-secret",
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(application, host="127.0.0.1", port=port, log_level="error")
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        assert server.started, "Test server did not start"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                channel=os.environ.get("BROWSER_CHANNEL", "msedge"), headless=True
            )
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1100})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script("localStorage.setItem('tab','shield')")
                page.goto(f"http://127.0.0.1:{port}/")
                page.locator("#staff-login-open").click()
                page.locator("#staff-username").fill("reviewer")
                page.locator("#staff-password").fill(password)
                page.locator("#staff-login-submit").click()
                expect(page.locator("#staff-login")).not_to_be_visible()
                expect(page.locator("#net")).to_have_class("tab on")
                expect(page.locator("#staff-welcome")).to_contain_text("Test Reviewer")
                expect(page.locator("#staff-login-open")).to_contain_text("Test Reviewer")
                expect(page.locator("#staff-result-list [data-review-alert]")).to_have_count(1)
                expect(page.locator("#review-version")).to_be_visible(timeout=15000)
                expect(page.locator("#review-preview")).to_contain_text("Latest Agent result")
                expect(page.locator("#case")).to_contain_text("Đánh giá nhiều lượt: 0/1")
                page.locator("#review-version").select_option(case["version_id"])
                expect(page.locator("#review-preview")).to_contain_text("First result <img")
                expect(page.locator("#review-preview img")).to_have_count(0)
                page.locator("#review-outcome").select_option("rejected")
                page.locator("#review-reason").fill(
                    "Checked customer explanation: a normal rent payment"
                )
                page.locator("#review-sources").select_option("apps:A")
                page.locator("#review-share").check()
                page.locator("#review-submit").click()
                expect(page.locator("#review-history")).to_contain_text(
                    "normal rent payment", timeout=15000
                )
                expect(page.locator("#staff-queue-counts")).to_contain_text("1 chờ xác minh")
                row = store.q("SELECT version_id,reviewer_id FROM case_reviews")[0]
                assert row["version_id"] == case["version_id"], (
                    "Review was attached to the wrong Agent version"
                )
                data = BackendAgentTools(store, alert).call("get_case_reviews", {})["data"]
                assert data["staff_reviews"][0]["outcome"] == "rejected"
                assert "normal rent payment" in data["staff_reviews"][0]["reason"]
                page.locator("#review-version").select_option(latest["version_id"])
                expect(page.locator("#review-preview")).to_contain_text("Latest Agent result")
                page.locator("#review-outcome").select_option("confirmed")
                page.locator("#review-reason").fill(
                    "Checked the current version against original source records"
                )
                page.locator("#review-sources").select_option("apps:A")
                page.locator("#review-submit").click()
                expect(page.locator("#staff-queue-counts")).to_contain_text(
                    "0 chờ xác minh", timeout=15000
                )
                page.locator("#verification").screenshot(
                    path=str(ROOT / ".tools/verification-ui.png")
                )
                page.locator("#staff-signout").click()
                expect(page.locator("#staff-signin")).to_be_visible()
                page.locator("#staff-signin").click()
                page.locator("#staff-username").fill("viewer")
                page.locator("#staff-password").fill(password)
                page.locator("#staff-login-submit").click()
                expect(page.locator("#review-form-container")).to_contain_text("chỉ xem")
                expect(page.locator("#review-submit")).to_have_count(0)
                persist_case(store, alert, {**latest, "run_id": "demo-only-check", "mode": "mock"})
                page.locator("#staff-refresh").click()
                expect(page.locator("#staff-queue-counts")).to_contain_text("0 kết quả Agent thật")
                expect(page.locator("#staff-result-list")).to_contain_text(
                    "Chưa có kết quả Agent thật"
                )
                expect(page.locator("#staff-run-selected")).to_be_visible()
                assert not errors, errors
                print(
                    json.dumps(
                        {
                            "browser_verification": "passed",
                            "model_calls": 0,
                            "checks": [
                                "staff login",
                                "automatic staff workspace",
                                "version selection",
                                "XSS escaping",
                                "review saved",
                                "Agent reads feedback",
                                "logout",
                                "viewer read-only",
                                "pending current version",
                                "empty Agent result queue",
                            ],
                        }
                    )
                )
            finally:
                browser.close()
    finally:
        if server:
            server.should_exit = True
        if thread:
            thread.join(timeout=10)
        fixture.doCleanups()


if __name__ == "__main__":
    run()
