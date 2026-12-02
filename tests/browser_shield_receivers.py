"""Run with Playwright and Edge. All UI assets and API examples are served offline."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


WEB = Path(__file__).resolve().parents[1] / "web"
TEXT = "Họ yêu cầu chuyển vào tài khoản 123 456 789."
BANK = {"kind": "bank_account", "raw": "123 456 789", "number": "123456789"}
WALLET = {"kind": "wallet", "raw": "998877665544", "number": "998877665544"}


def run():
    analysis = {"verdict": "suspicious", "reasons": ["Cần xác minh"], "advice": "Liên hệ đơn vị nhận.",
                "indicators": {"accounts": [], "urls": [], "phones": []}, "unresolved_receivers": [BANK]}
    responses = {
        "/api/shield/samples": [],
        "/api/shield/analyze": analysis,
        "/api/reports": {"report_id": "R-demo", "unresolved_receivers": [BANK]},
        "/api/khach/inbox": [{"msg_id": 1, "body": TEXT, "ts": "2026-12-02", "sender": "Người gửi"}],
        "/api/khach/me": {"name": "Demo", "phone": "", "balance": 0, "loan": {}, "contacts": []},
        "/api/khach/report/1": {**analysis, "unresolved_receivers": [WALLET], "verdict": "safe",
                               "mode": "luật (AI lỗi)", "confidence": 0.4},
        "/api/khach/chat/conversations": {"items": []},
    }
    chat_writes = []

    def route_request(route):
        path = urlsplit(route.request.url).path
        if path.startswith("/api/"):
            if path.startswith("/api/khach/chat/") and route.request.method == "POST":
                chat_writes.append(path)
            route.fulfill(json=responses.get(path, []))
            return
        filename = WEB / path.lstrip("/")
        if filename.is_dir():
            filename = filename / "index.html"
        if filename.is_file():
            route.fulfill(path=filename)
        else:
            route.fulfill(status=404)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            context = browser.new_context()
            context.route("**/*", route_request)
            context.add_init_script("localStorage.setItem('tab', 'shield')")
            page = context.new_page()
            page.goto("http://localhost/")
            page.locator("#shield-text").fill(TEXT)
            page.locator("#shield-go").click()
            result = page.locator("#shield-out")
            expect(result).to_contain_text("123 456 789 · Chưa rõ ngân hàng")
            expect(result).to_contain_text("Trên biên lai, ngân hàng nhận tiền là ngân hàng nào?")
            expect(result.get_by_text("Dấu vết trích được")).to_have_count(0)
            expect(page.locator("#shield-text")).to_have_value(TEXT)
            page.locator("#shield-clarify").click()
            expect(page.locator("#shield-text")).to_be_focused()
            page.keyboard.insert_text(" tại ACB")
            expect(page.locator("#shield-text")).to_have_value(TEXT.replace("789.", "789 tại ACB."))
            page.locator("#shield-report").click()
            expect(page.locator("#shield-report-out")).to_contain_text("123 456 789 · Chưa rõ ngân hàng")
            analysis.pop("unresolved_receivers")
            analysis["graph_memory"] = [{"id": "123456789", "recipient_label": "ACB 123456789",
                                         "labels": ["Đã xác minh"]}]
            analysis["times_reported"] = 2
            page.locator("#shield-go").click()
            expect(result).to_contain_text("ACB 123456789")
            expect(result).to_contain_text("2 tin báo có dấu vết trùng")
            expect(result.get_by_text("Số nhận tiền cần xác minh")).to_have_count(0)

            analysis.update(verdict="safe", mode="rules_fallback", confidence=0.4, times_reported=0, graph_memory=[])
            page.locator("#shield-go").click()
            expect(result.locator(".verdict")).to_have_text("Chưa thấy dấu hiệu rõ")
            expect(result).to_contain_text("luật dự phòng")
            expect(result.locator(".v-allow")).to_have_count(0)
            analysis.update(mode="luật (chưa cấu hình AI)", confidence=0.8)
            page.locator("#shield-go").click()
            expect(result.locator(".verdict.v-allow")).to_contain_text("An toàn")

            page.goto("http://localhost/vi/")
            page.locator('[data-go="inbox"]:visible').first.click()
            page.locator("#inbox .msg").click()
            page.locator("#m-report").click()
            expect(page.locator("#m-result")).to_contain_text("998877665544 · Cần xác minh ví nhận tiền")
            expect(page.locator("#m-result h2")).to_have_text("Chưa thấy dấu hiệu rõ")
            expect(page.locator("#m-result")).to_contain_text("luật dự phòng")
            page.locator("#m-clarify").click()
            draft = page.locator("#chat-text")
            expect(draft).to_be_focused()
            assert "998877665544" in draft.input_value()
            page.keyboard.insert_text("Ví Ánh Trăng")
            assert "Ví Ánh Trăng" in draft.input_value()
            assert not chat_writes
        finally:
            browser.close()


if __name__ == "__main__":
    run()
