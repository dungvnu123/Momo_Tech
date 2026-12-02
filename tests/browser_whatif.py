"""Run explicitly with a dedicated TEST_DATABASE_URL: python tests/browser_whatif.py.

Uses temporary PostgreSQL schemas, a local FastAPI server and a real browser.
No provider is configured and the original case must remain unchanged.
"""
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
assert urlsplit(os.environ["TEST_DATABASE_URL"]).path.endswith("_test"), "Browser database must end in _test"
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
for key in ("LLM_API_KEY", "THIENLA_PASSWORD", "APP_API_KEY", "DEMO_AUTOFILL", "SIM_AUTOSTART",
            "THIENLA_BEHIND_PROXY", "STAFF_TEST_ENABLED"):
    os.environ[key] = ""
os.environ["AI_REALTIME_ENABLED"] = "0"

import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.backend.cases.repository import persist_case
from app.main import create_app
from app.services.tool_llm import UnconfiguredToolLLMClient
from realtime.fixtures import RealtimeFixture


def business_snapshot(store):
    return {table: store.q(f"SELECT * FROM {table} ORDER BY 1")
            for table in ("alerts", "cases", "case_versions", "case_reviews", "apps", "transfers", "reports", "ring_accounts")}


def run():
    fixture = RealtimeFixture()
    fixture.setUp()
    server = thread = None
    try:
        store = fixture.store
        store.run("ALTER TABLE apps ADD COLUMN status TEXT DEFAULT 'DISBURSED'")
        store.run("ALTER TABLE apps ADD COLUMN ip TEXT DEFAULT '10.1.2.3'")
        store.run("UPDATE apps SET ip_type='vpn'")
        original = store.apps(["A"])[0]
        second = {**original, "app_id": "B", "phone": "0900000099", "device_id": "SECOND DEVICE",
                  "ref1_phone": "0911111111", "ref2_phone": "0922222222", "ip": "10.1.2.4"}
        store.run("INSERT INTO apps (" + ",".join(second) + ") VALUES (" + ",".join("?" for _ in second) + ")", *second.values())
        store.run("DELETE FROM reports")
        store.run("DELETE FROM transfers")
        store.run("UPDATE alerts SET day='2026-11-01',kind='cluster',title='What-if browser test',"
                  "reason='Shared IP needs checking',severity='cao',priority=20,confidence=0.5,size=2,n_reports=0,"
                  "app_ids='[\"A\",\"B\"]',signals='[\"ekyc\",\"ip_block\"]'")
        alert = store.alert("AL1")
        original_case = {
            "verdict": "inconclusive", "confidence": 0.5, "members": [], "victims": [],
            "summary": "Original result must be preserved", "mode": "deepseek", "status": "completed",
            "run_id": "browser-original", "as_of": alert["ts"], "evidence": [], "actions": ["Check independent sources"],
            "cluster_assessment": {"level": "insufficient_data", "reason": "Shared IP alone is not proof", "evidence": [], "limitations": []},
            "application_assessments": [
                {"app_id": "A", "role": "suspected_participant", "reason": "Prior assessment A", "evidence": [], "missing_information": []},
                {"app_id": "B", "role": "possible_victim", "reason": "Prior assessment B", "evidence": [], "missing_information": []},
            ],
        }
        persist_case(store, alert, original_case)
        application = create_app(
            tool_llm_client=UnconfiguredToolLLMClient(), backend_database=fixture.fixture.database,
            graph_database=fixture.graph, service_api_key="", web_password="browser-whatif-password",
            web_secret="browser-whatif-test-only", usage_store=False,
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        assert server.started, "Test server did not start"
        before = business_snapshot(store)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL", "msedge"), headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1100}, reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script("localStorage.setItem('tab','net')")
                page.goto(f"http://127.0.0.1:{port}/")
                expect(page.locator("#login")).to_be_visible()
                page.locator("#login-pw").fill("browser-whatif-password")
                page.locator("#login-form button[type=submit]").click()
                expect(page.locator("#login")).not_to_be_visible()
                expect(page.locator("#alert-list .item")).to_have_count(1)
                page.locator("#alert-list .item").first.click()
                expect(page.locator("#whatif-label")).to_have_text("Mong manh")
                expect(page.locator("[data-whatif-ai]")).to_have_count(0)
                page.locator("#whatif-chips [data-family=ekyc]").click()
                expect(page.locator("#whatif-result .wf-compare")).to_be_visible()
                expect(page.locator("[data-whatif-ai]")).to_have_count(0)
                page.locator("#whatif-chips [data-family=ip]").click()
                expect(page.locator("[data-whatif-ai]")).to_be_visible()
                expect(page.locator("#whatif-result .wf-dec.skip")).to_be_visible()
                with page.expect_response("**/api/alerts/AL1/what-if-runs") as response:
                    page.locator("[data-whatif-ai]").click()
                started = response.value.json()
                assert response.value.status == 202, started
                assert started["kind"] == "what_if" and started["drop"] == "ip", started
                assert started["base_version_id"] == original_case["version_id"], started
                ai = page.locator("#whatif-ai-result")
                expect(ai.locator(".wf-ai-heading .tag")).to_have_text("Theo luật", timeout=15000)
                expect(ai).to_contain_text(original_case["version_id"])
                expect(ai.locator(".wf-app-comparisons article")).to_have_count(2)
                expect(ai.locator(".wf-app-comparisons article").first).to_contain_text("Nghi liên quan phối hợp")
                expect(ai.locator(".wf-app-comparisons article").nth(1)).to_contain_text("Có dấu hiệu bị hại")
                expect(ai.locator(".wf-role-compare span").nth(1)).to_contain_text("Chưa xác định vai trò")
                expect(ai).to_contain_text("chưa dẫn được bản ghi độc lập")
                expect(ai).to_contain_text("Cần xác minh thêm")
                expect(page.locator("[data-whatif-ai]")).to_be_enabled(timeout=15000)
                assert business_snapshot(store) == before, "What-if changed the original business records"
                stored = store.q("SELECT kind,status,mode,base_version_id,result FROM investigation_runs WHERE run_id=?", started["run_id"])[0]
                assert (stored["kind"], stored["status"], stored["mode"]) == ("what_if", "completed", "rule"), stored
                assert stored["base_version_id"] == original_case["version_id"]
                result = json.loads(stored["result"])
                assert all(row["after_role"] == "undetermined" for row in result["application_comparisons"])
                assert result["independent_evidence"] == []
                assert page.request.get(f"http://127.0.0.1:{port}/api/alerts/AL1/investigation-runs").json() == []
                page.locator("#case-tab-assessment").click()
                expect(page.locator("#case")).to_contain_text("Original result must be preserved")
                page.locator("#case-tab-relations").click()
                page.set_viewport_size({"width": 390, "height": 844})
                ai.scroll_into_view_if_needed()
                assert not page.evaluate("document.documentElement.scrollWidth > innerWidth + 1"), "What-if overflows phone viewport"
                expect(ai.locator(".wf-app-comparisons article").first).to_be_visible()
                page.locator("#whatif").screenshot(path=str(ROOT / ".tools/whatif-mobile.png"))
                page.locator("#whatif-chips [data-family=ip]").click()
                expect(page.locator("#whatif-result")).to_be_empty()
                assert not errors, errors
                print(json.dumps({"browser_whatif": "passed", "model_calls": 0,
                                  "checks": ["shared login", "IP-only AI button", "real POST and SSE rule fallback",
                                             "pinned base version", "before-after individual roles", "no invented evidence",
                                             "original records unchanged", "normal run list excludes what-if",
                                             "390px layout", "reset clears result", "no browser errors"]}))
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
