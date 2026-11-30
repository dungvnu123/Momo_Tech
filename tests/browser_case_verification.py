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
    "STAFF_TEST_ENABLED",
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
            "mode": "deepseek",
            "status": "completed",
            "run_id": "first",
            "evidence": [],
            "actions": ["Check sources"],
            "benign_explanation": "An ordinary payment is possible",
            "tool_steps": [
                {
                    "tool_call_id": "transfer-source",
                    "name": "get_transfer",
                    "result": {
                        "ok": True,
                        "data": {
                            "transfer": {
                                "record_id": "transfers:T1",
                                "app_id": "A",
                                "transfer_id": "T1",
                                "amount": 5000000,
                                "status": "held",
                                "recipient_name_matches_applicant": None,
                                "prior_transfers_to_recipient": 0,
                                "note": "<img src=x onerror=alert(1)>",
                            },
                            "as_of": alert["ts"],
                        },
                    },
                }
            ],
            "transaction_assessments": [
                {
                    "transfer_id": "T1",
                    "recommendation": "review",
                    "reason": "Check whether this is a normal rent payment",
                    "evidence": [
                        {
                            "claim": "Check the original transfer",
                            "source": "transfer-source",
                            "record_ids": ["transfers:T1"],
                        }
                    ],
                }
            ],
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
                page.emulate_media(reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script("localStorage.setItem('tab','shield')")
                page.goto(f"http://127.0.0.1:{port}/")
                page.route("**/api/metrics", lambda route: route.fulfill(status=503, json={}))
                page.locator("#tab-overview").click()
                expect(page.locator("#overview .tab-load-error")).to_be_visible()
                page.unroute("**/api/metrics")
                page.route("**/api/metrics", lambda route: route.fulfill(json={}))
                page.locator("#overview .tab-load-error button").click()
                expect(page.locator("#funnel .step")).to_have_count(5)
                page.locator("#overview-refresh").click()
                expect(page.locator("#overview-refresh")).to_be_enabled()
                expect(page.locator("#overview-status-error")).not_to_be_visible()
                page.locator("#tab-shield").click()
                page.locator("#staff-login-open").click()
                page.locator("#staff-username").fill("reviewer")
                page.locator("#staff-password").fill(password)
                page.locator("#staff-login-submit").click()
                expect(page.locator("#staff-login")).not_to_be_visible()
                expect(page.locator("#net")).to_be_visible()
                expect(page.locator("#staff-welcome")).to_contain_text("Test Reviewer")
                expect(page.locator("#staff-login-open")).to_contain_text("Test Reviewer")
                expect(page.locator("#staff-result-list [data-review-alert]")).to_have_count(1)
                expect(page.locator("#review-version")).to_be_visible(timeout=15000)
                expect(page.locator("#case-tab-verification")).to_have_attribute(
                    "aria-selected", "true"
                )
                page.locator("#case-tab-relations").click()
                expect(page.locator("#graph")).to_be_visible()
                page.locator("#case-tab-relations").press("ArrowRight")
                expect(page.locator("#case-panel-assessment")).to_be_visible()
                expect(page.locator("#case-panel-relations")).not_to_be_visible()
                page.locator("#case-tab-assessment").press("ArrowRight")
                expect(page.locator("#review-version")).to_be_visible()
                pending_queue = []
                queue_pattern = "**/api/cases/review-queue**"
                page.route(queue_pattern, lambda route: pending_queue.append(route))
                with page.expect_request(queue_pattern):
                    page.evaluate("() => { void loadStaffWorkspace({openFirst:true}); }")
                page.locator("#alert-list .item").first.click()
                expect(page.locator("#case-panel-relations")).to_be_visible()
                expect(page.locator("#review-preview")).to_contain_text("Latest Agent result")
                assert len(pending_queue) == 1
                pending_queue.pop().continue_()
                expect(page.locator("#staff-result-list [data-review-alert]")).to_have_count(1)
                expect(page.locator("#case-panel-relations")).to_be_visible()
                page.unroute(queue_pattern)
                page.locator("#case-tab-verification").click()
                expect(page.locator("#review-preview")).to_contain_text("Latest Agent result")
                evidence = page.locator("#review-preview .case-evidence").first
                evidence.locator("summary").click()
                expect(evidence.locator(".source-fields").first).to_be_visible()
                expect(evidence).to_contain_text("Mã giao dịch")
                expect(evidence).to_contain_text("5.000.000 ₫")
                expect(evidence).to_contain_text("Đang tạm giữ")
                expect(evidence).to_contain_text("Chưa có dữ liệu")
                expect(
                    evidence.get_by_text("Số giao dịch trước tới người nhận", exact=True)
                    .locator("..")
                    .locator("dd")
                ).to_have_text("0")
                expect(evidence.locator("pre, img")).to_have_count(0)
                page.route(
                    "**/api/alerts/AL1/investigation-runs",
                    lambda route: (
                        route.fulfill(
                            json={
                                "run_id": "browser-source-test",
                                "alert_id": "AL1",
                                "status": "running",
                            }
                        )
                        if route.request.method == "POST"
                        else route.continue_()
                    ),
                )
                step_event = {
                    "type": "step",
                    "tool": "get_transfer",
                    "thought": "Read original transfer",
                    "result": json.dumps(case["tool_steps"][0]["result"]),
                }
                step_count = 80
                stream_body = "".join(
                    "data: "
                    + json.dumps(
                        {**step_event, "thought": f"Read original transfer {index + 1}"}
                    )
                    + "\n\n"
                    for index in range(step_count)
                ) + (
                    "data: "
                    + json.dumps({"type": "case", "case": latest})
                    + '\n\nevent: end\ndata: {"status":"completed"}\n\n'
                )
                page.route(
                    "**/api/investigation-runs/browser-source-test/events",
                    lambda route: route.fulfill(content_type="text/event-stream", body=stream_body),
                )
                page.locator("#investigate").click()
                expect(page.locator("#case-panel-assessment")).to_be_visible()
                page.locator("#case-tab-log").click()
                log = page.locator("#log")
                expect(log.locator(":scope > li")).to_have_count(step_count)
                tool_result = log.locator(".tool-data").first
                tool_result.locator("summary").click()
                expect(tool_result).to_contain_text("5.000.000 ₫")
                expect(tool_result).to_contain_text("Mã giao dịch")
                expect(tool_result.locator("pre, img")).to_have_count(0)
                expect(tool_result).not_to_contain_text('"ok"')
                log.scroll_into_view_if_needed()
                log_metrics = log.evaluate(
                    """log => ({
                        height: log.clientHeight,
                        contentHeight: log.scrollHeight,
                        overflow: getComputedStyle(log).overflowY,
                        bottom: log.getBoundingClientRect().bottom,
                        stageBottom: document.querySelector('#case-stage').getBoundingClientRect().bottom,
                        toolsTop: document.querySelector('.operations-tools').getBoundingClientRect().top,
                        footerTop: document.querySelector('.workspace-footer').getBoundingClientRect().top
                    })"""
                )
                assert log_metrics["height"] <= 561, log_metrics
                assert log_metrics["contentHeight"] > log_metrics["height"] * 5, log_metrics
                assert log_metrics["overflow"] in ("auto", "scroll"), log_metrics
                assert log_metrics["bottom"] <= log_metrics["stageBottom"], log_metrics
                assert log_metrics["bottom"] <= log_metrics["toolsTop"], log_metrics
                assert log_metrics["bottom"] <= log_metrics["footerTop"], log_metrics
                log_box = log.bounding_box()
                page.mouse.move(log_box["x"] + 5, log_box["y"] + log_box["height"] / 2)
                window_y = page.evaluate("window.scrollY")
                page.mouse.wheel(0, 50000)
                page.wait_for_function(
                    """() => {
                        const log = document.querySelector('#log');
                        return log.scrollTop >= log.scrollHeight - log.clientHeight - 1;
                    }"""
                )
                expect(log.locator(":scope > li").last).to_contain_text(
                    f"Read original transfer {step_count}"
                )
                expect(log.locator(":scope > li").last).to_be_in_viewport(ratio=1)
                page.mouse.wheel(0, 1200)
                page.evaluate(
                    "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
                )
                assert abs(page.evaluate("window.scrollY") - window_y) <= 1, (
                    "Scrolling the investigation log moved the whole page"
                )
                expect(page.locator("#case")).to_contain_text("Đánh giá nhiều lượt: 0/1")
                page.locator("#case-tab-verification").click()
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
                mobile = browser.new_page(
                    viewport={"width": 390, "height": 844}, reduced_motion="reduce"
                )
                mobile.on("pageerror", lambda error: errors.append(str(error)))
                mobile.add_init_script("localStorage.setItem('tab','net')")
                mobile.goto(f"http://127.0.0.1:{port}/")
                expect(mobile.locator("#login")).to_be_visible()
                expect(mobile.locator("#login-pw")).to_be_visible()
                mobile.locator("#login-as-staff").click()
                expect(mobile.locator("#login")).not_to_be_visible()
                expect(mobile.locator("#staff-username")).to_be_visible()
                mobile.locator("#staff-login-close").click()
                expect(mobile.locator("#login")).to_be_visible()
                mobile.locator("#login-as-staff").click()
                mobile.locator("#staff-username").fill("reviewer")
                mobile.locator("#staff-password").fill(password)
                mobile.locator("#staff-login-submit").click()
                expect(mobile.locator("#staff-welcome")).to_contain_text("Test Reviewer")
                expect(mobile.locator("#login")).not_to_be_visible()
                mobile.locator("#sidebar-toggle").click()
                expect(mobile.locator("#tab-shield")).to_be_visible()
                mobile.locator("#tab-shield").click()
                expect(mobile.locator("#sidebar-toggle")).to_have_attribute(
                    "aria-expanded", "false"
                )
                mobile.locator("#global-search").fill("A")
                mobile.locator("#global-search").press("Enter")
                expect(mobile.locator("#f-q")).to_have_value("A")
                expect(mobile.locator("#alert-list .item")).to_have_count(1)
                for width in (320, 390, 768, 1024):
                    mobile.set_viewport_size({"width": width, "height": 950})
                    mobile.evaluate(
                        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
                    )
                    for panel in ("relations", "assessment", "verification", "log"):
                        mobile.evaluate("name => selectCasePanel(name)", panel)
                        assert not mobile.evaluate(
                            "document.documentElement.scrollWidth > innerWidth + 1"
                        ), (width, panel)
                formatting = mobile.evaluate(
                    "({money:formatMoney(5000000),missing:formatMoney(null),zero:formatCount(0),time:formatDateTime('2026-11-01T02:00:00Z')})"
                )
                assert formatting["money"].replace("\u00a0", " ") == "5.000.000 ₫"
                assert formatting["missing"] == "—" and formatting["zero"] == "0"
                assert formatting["time"] == "09:00 · 01/11/2026"
                mobile.close()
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
                                "readable source records without raw JSON",
                                "readable streamed tool results",
                                "long streamed investigation log scrolls inside its panel",
                                "log scrolling does not move the page or overlap its footer",
                                "risk-to-staff login with cancellation",
                                "mobile navigation and global search",
                                "shared Vietnamese formatting",
                                "case tabs and keyboard navigation",
                                "new Agent result opens assessment",
                                "late workspace response preserves chosen alert",
                                "all case panels fit phone and tablet screens",
                                "overview initial error and retry",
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
