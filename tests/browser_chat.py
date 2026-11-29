"""Run with a dedicated TEST_DATABASE_URL: uv run python tests/browser_chat.py."""

import base64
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
assert os.environ.get("TEST_DATABASE_URL"), "Set a dedicated TEST_DATABASE_URL"
assert urlsplit(os.environ["TEST_DATABASE_URL"]).path.endswith("_test")
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
for key in (
    "LLM_API_KEY",
    "APP_API_KEY",
    "STAFF_TEST_ENABLED",
    "THIENLA_PASSWORD",
    "DEMO_AUTOFILL",
    "SIM_AUTOSTART",
):
    os.environ[key] = ""
os.environ["AI_REALTIME_ENABLED"] = "0"

import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.main import create_app
from realtime.fixtures import RealtimeFixture
from realtime.test_chat import ChatModel


def run():
    fixture = RealtimeFixture()
    fixture.setUp()
    server = thread = None
    try:
        fixture.store.run(
            "CREATE TABLE schedule(app_id TEXT,term_no INTEGER,due_date TEXT,total_due BIGINT)"
        )
        fixture.store.run(
            "ALTER TABLE khach_accounts ADD COLUMN scenario TEXT DEFAULT 'Tài khoản mô phỏng'"
        )
        fixture.store.run(
            "INSERT INTO khach_inbox(phone,ts,sender,body,kind,is_read) VALUES "
            "('0900000001','2026-11-01T09:00:00','Người gửi chưa xác minh','Chuyển phí xác minh vào ACB 001234567890','unknown',false)"
        )
        fixture.store.run(
            "INSERT INTO khach_accounts SELECT '0900000002',app_id,'Khách thứ hai',pin_salt,pin_hash,0,scenario "
            "FROM khach_accounts LIMIT 1"
        )
        model = ChatModel()
        application = create_app(
            tool_llm_client=model,
            backend_database=fixture.fixture.database,
            service_api_key="",
            web_password="risk-password",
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
        assert server.started
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                channel=os.environ.get("BROWSER_CHANNEL", "msedge"), headless=True
            )
            try:
                page = browser.new_page(
                    viewport={"width": 1440, "height": 1050}, reduced_motion="reduce"
                )
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{port}/vi/")
                expect(page.locator("#demo-phones, .persona")).to_have_count(0)
                page.locator("#l-phone").fill("0900000001")
                page.locator("#l-pin").fill("123456")
                page.locator("#login-form button[type=submit]").click()
                expect(page.locator("#s-home")).to_be_visible()
                page.locator('[data-go="chat"]').click()
                expect(page.locator("#chat-welcome")).to_be_visible()
                page.locator("[data-chat-prompt]").first.click()
                expect(page.locator("#chat-text")).not_to_have_value("")
                page.locator("#chat-text").fill(
                    "Tin này có đáng ngờ không? Chuyển phí xác minh vào ACB 001234567890"
                )
                page.locator("#chat-send").click()
                expect(page.locator(".chat-assistant")).to_have_count(1)
                expect(page.locator(".chat-assistant")).to_contain_text("Cần thận trọng")
                expect(page.locator(".chat-assistant img")).to_have_count(0)
                expect(page.locator(".chat-assistant")).to_contain_text("<img src=x")
                page.locator(".chat-sources summary").click()
                expect(page.locator(".chat-sources a")).to_have_attribute(
                    "href", "https://example.com/notice"
                )
                expect(page.locator(".chat-search-suggestions iframe")).to_have_attribute(
                    "sandbox", "allow-popups allow-popups-to-escape-sandbox"
                )
                expect(page.locator("#chat-send")).to_be_enabled()
                conversation_id = page.locator("#chat-conversation").input_value()
                assert conversation_id
                formatting = page.evaluate("""() => {
                  const box = document.createElement('div');
                  box.innerHTML = chatProse('**<img src=x>**' + String.fromCharCode(92) + 'nDòng tiếp theo');
                  return {images:box.querySelectorAll('img').length, bold:box.querySelectorAll('strong').length, text:box.textContent};
                }""")
                assert formatting["images"] == 0 and formatting["bold"] == 1
                assert "\nDòng tiếp theo" in formatting["text"]
                pending_pattern = f"**/api/khach/chat/conversations/{conversation_id}"
                page.route(
                    pending_pattern,
                    lambda route: route.fulfill(
                        json={
                            "turns": [
                                {
                                    "request_id": "pending-ui",
                                    "message": "Test pending",
                                    "status": "running",
                                }
                            ]
                        }
                    ),
                )
                page.locator("#chat-reload").click()
                expect(page.locator("#chat-send")).to_be_disabled()
                page.unroute(pending_pattern)
                page.route(pending_pattern, lambda route: route.abort())
                expect(page.locator("#chat-error")).to_be_visible(timeout=8000)
                expect(page.locator("#chat-reload")).to_be_enabled()
                page.unroute(pending_pattern)
                page.locator("#chat-reload").click()
                expect(page.locator(".chat-assistant")).to_have_count(1)
                page.screenshot(path=str(ROOT / ".tools/chat-desktop.png"), full_page=True)
                page.locator("#chat-text").fill(
                    "Tôi chưa chuyển tiền. ACB 001234567890 có tin báo chưa?"
                )
                page.locator("#chat-send").click()
                expect(page.locator(".chat-assistant")).to_have_count(2)
                page.reload()
                expect(page.locator("#s-home")).to_be_visible()
                page.locator('[data-go="chat"]').click()
                expect(page.locator(".chat-assistant")).to_have_count(2)
                for width in (320, 390, 768, 1440):
                    page.set_viewport_size({"width": width, "height": 950})
                    page.evaluate(
                        "() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
                    )
                    assert not page.evaluate(
                        "document.documentElement.scrollWidth > innerWidth + 1"
                    ), width
                    if width == 390:
                        page.locator("#s-chat").scroll_into_view_if_needed()
                        page.screenshot(path=str(ROOT / ".tools/chat-mobile.png"), full_page=True)
                page.locator("#chat-new").click()
                expect(page.locator("#chat-welcome")).to_be_visible()
                png = base64.b64decode(
                    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII="
                )
                page.locator("#chat-image").set_input_files(
                    {"name": "tin-nhan.png", "mimeType": "image/png", "buffer": png}
                )
                expect(page.locator("#chat-image-preview")).to_be_visible()
                page.locator("#chat-send").click()
                expect(page.locator(".chat-assistant")).to_have_count(1)
                expect(page.locator(".chat-user details")).to_contain_text("ACB 001234567890")
                expect(page.locator("#chat-image-preview")).not_to_be_visible()
                expect(page.locator("#chat-conversation option")).to_have_count(3)
                page.locator('#s-chat [data-go="home"]').click()
                page.locator('#s-home [data-go="inbox"]').click()
                page.locator("#inbox .msg").first.click()
                page.locator("#m-chat").click()
                assert "ACB 001234567890" in page.locator("#chat-text").input_value()
                expect(page.locator("#chat-welcome")).to_be_visible()
                page.locator('#s-chat [data-go="home"]').click()
                page.locator("#logout").click()
                expect(page.locator("#s-login")).to_be_visible()
                expect(page.locator("#chat-messages")).to_be_empty()
                page.locator("#l-phone").fill("0900000002")
                page.locator("#l-pin").fill("123456")
                page.locator("#login-form button[type=submit]").click()
                expect(page.locator("#s-home")).to_be_visible()
                page.locator('[data-go="chat"]').click()
                expect(page.locator("#chat-welcome")).to_be_visible()
                expect(page.locator("#chat-conversation option")).to_have_count(1)
                assert (
                    page.request.get(
                        f"http://127.0.0.1:{port}/api/khach/chat/conversations/{conversation_id}"
                    ).status
                    == 404
                )
                model.failure = "timeout"
                page.locator("#chat-text").fill("Chuyển phí xác minh vào ACB 001234567890")
                page.locator("#chat-send").click()
                expect(page.locator("#chat-error")).to_be_visible()
                expect(page.locator("#chat-text")).not_to_have_value("")
                model.failure = None
                page.locator("#chat-send").click()
                expect(page.locator(".chat-assistant")).to_have_count(1)
                expect(page.locator("#chat-error")).not_to_be_visible()
                assert (
                    fixture.store.q(
                        "SELECT COUNT(*) AS n FROM chat_turns t JOIN chat_conversations c USING(conversation_id) WHERE c.phone='0900000002'"
                    )[0]["n"]
                    == 1
                )
                assert not errors, errors
                print(
                    json.dumps(
                        {
                            "browser_chat": "passed",
                            "model_calls": "fake only",
                            "checks": [
                                "customer login",
                                "multi-turn chat",
                                "sources",
                                "HTML escaping",
                                "sandboxed search suggestions",
                                "reload history",
                                "image input and transcription",
                                "new conversation",
                                "inbox handoff",
                                "logout clears state",
                                "cross-account isolation",
                                "retry same message",
                                "phone/tablet/desktop layout",
                                "pending request network recovery",
                                "safe bold and line-break formatting",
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
