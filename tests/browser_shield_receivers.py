"""Run with Playwright and Edge. All UI assets and API examples are served offline."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


WEB = Path(__file__).resolve().parents[1] / "web"
TEXT = "Họ yêu cầu chuyển vào tài khoản 123 456 789."
BANK = {"kind": "bank_account", "raw": "123 456 789", "number": "123456789"}
WALLET = {"kind": "wallet", "raw": "998877665544", "number": "998877665544"}


def check_recovery_guide(panel, posts):
    guide = panel.locator("details.shield-recovery")
    summary = guide.locator("summary")
    steps = guide.locator("ol")
    snapshot = posts.copy()
    expect(summary).to_be_visible()
    expect(steps).to_be_hidden()
    summary.focus()
    summary.press("Enter")
    expect(steps).to_be_visible()
    for guidance in ("ngân hàng hoặc ví", "tra soát", "tạm khóa", "nhà mạng", "biên lai"):
        expect(steps).to_contain_text(guidance)
    summary.press("Enter")
    expect(steps).to_be_hidden()
    assert posts == snapshot, "Opening recovery advice must not submit or change a report"


def run():
    analysis = {"verdict": "suspicious", "reasons": ["Cần xác minh"], "advice": "Liên hệ đơn vị nhận.",
                "indicators": {"accounts": [], "urls": [], "phones": []}, "unresolved_receivers": [BANK]}
    responses = {
        "/api/shield/samples": [],
        "/api/shield/analyze": analysis,
        "/api/reports": {"report_id": "R-demo", "unresolved_receivers": [BANK], "verdict": "inconclusive",
                         "mode": "rules_fallback", "assessment_status": "inconclusive", "confidence": 0.8},
        "/api/khach/inbox": [{"msg_id": 1, "body": TEXT, "ts": "2026-12-02", "sender": "Người gửi"},
                             {"msg_id": 2, "body": TEXT, "ts": "2026-12-01", "sender": "Tin đã xem",
                              "reported_verdict": "inconclusive"}],
        "/api/khach/me": {"name": "Demo", "phone": "", "balance": 0, "loan": {}, "contacts": []},
        "/api/khach/report/1": {**analysis, "unresolved_receivers": [WALLET], "verdict": "inconclusive",
                               "mode": "luật (AI lỗi)", "assessment_status": "inconclusive", "confidence": 0.4},
        "/api/khach/chat/conversations": {"items": []},
    }
    posts, unavailable = [], set()

    def route_request(route):
        path = urlsplit(route.request.url).path
        if path.startswith("/api/"):
            if route.request.method == "POST":
                posts.append(path)
            if path in unavailable:
                route.fulfill(status=503, json={"detail": "Dịch vụ tạm gián đoạn"})
                return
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
            staff = page.locator("#shield")
            check_recovery_guide(staff, posts)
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
            expect(page.locator("#shield-report-out")).to_contain_text("Chưa thể kết luận")
            analysis.pop("unresolved_receivers")
            analysis["graph_memory"] = [{"id": "123456789", "recipient_label": "ACB 123456789",
                                         "labels": ["Đã xác minh"]}]
            analysis["times_reported"] = 2
            page.locator("#shield-go").click()
            expect(result).to_contain_text("ACB 123456789")
            expect(result).to_contain_text("2 tin báo có dấu vết trùng")
            expect(result.get_by_text("Số nhận tiền cần xác minh")).to_have_count(0)

            analysis.update(times_reported=0, graph_memory=[], reasons=["Tin này khớp mẫu an toàn."],
                            advice="Tin này có vẻ an toàn.")
            for verdict, confidence, mode in (
                ("safe", 0.4, "rules_fallback"), ("safe", 0.8, "rules_fallback"),
                ("safe", 0.95, "luật (chưa cấu hình AI)"), ("suspicious", 0.5, "rules_fallback"),
            ):
                analysis.update(verdict=verdict, confidence=confidence, mode=mode)
                page.locator("#shield-go").click()
                expect(result.locator(".verdict")).to_have_text("Chưa thể kết luận")
                expect(result).to_contain_text("luật dự phòng")
                expect(result).not_to_contain_text("an toàn", ignore_case=True)
                expect(result.locator(".v-allow, .v-warn")).to_have_count(0)
            check_recovery_guide(staff, posts)
            analysis.update(verdict="suspicious", confidence=0.8, mode="rules_fallback",
                            reasons=["Người gửi bị yêu cầu nộp phí."], advice="Dừng gửi thêm tiền.")
            page.locator("#shield-go").click()
            expect(result.locator(".verdict.v-warn")).to_contain_text("Đáng ngờ")
            expect(result).to_contain_text("Dừng gửi thêm tiền.")
            analysis.update(verdict="safe", confidence=0.4, mode="deepseek",
                            reasons=["Người gửi đã đối chiếu giao dịch."], advice="Giữ lại chứng từ.")
            page.locator("#shield-go").click()
            expect(result.locator(".verdict.v-allow")).to_contain_text("An toàn")
            expect(result).to_contain_text("Phân tích bởi DeepSeek")
            expect(result).to_contain_text("Giữ lại chứng từ.")
            check_recovery_guide(staff, posts)
            unavailable.add("/api/shield/analyze")
            page.locator("#shield-go").click()
            expect(result).to_contain_text("Chưa phân tích được")
            check_recovery_guide(staff, posts)

            page.goto("http://localhost/vi/")
            page.locator('[data-go="inbox"]:visible').first.click()
            old = page.locator("#inbox .msg").filter(has_text="Tin đã xem")
            expect(old.locator(".tag")).to_have_text("đã báo")
            expect(old.locator(".tag.ok, .tag.bad")).to_have_count(0)
            with page.expect_response(lambda res: res.url.endswith("/inbox/2/read")):
                old.click()
            expect(page.locator("#m-result h2")).to_have_text("Chưa thể kết luận")
            expect(page.locator("#m-report")).to_be_disabled()
            check_recovery_guide(page.locator("#s-msg"), posts)
            page.get_by_role("button", name="Về hộp tin").click()
            with page.expect_response(lambda res: res.url.endswith("/inbox/1/read")):
                page.locator("#inbox .msg").filter(has_text="Người gửi").click()
            message = page.locator("#s-msg")
            check_recovery_guide(message, posts)
            unavailable.add("/api/khach/report/1")
            page.locator("#m-report").click()
            expect(page.locator("#m-result .err")).to_be_visible()
            check_recovery_guide(message, posts)
            unavailable.remove("/api/khach/report/1")
            page.locator("#m-report").click()
            expect(page.locator("#m-result")).to_contain_text("998877665544 · Cần xác minh ví nhận tiền")
            expect(page.locator("#m-result h2")).to_have_text("Chưa thể kết luận")
            expect(page.locator("#m-result")).to_contain_text("luật dự phòng")
            check_recovery_guide(message, posts)
            page.locator("#m-clarify").click()
            draft = page.locator("#chat-text")
            expect(draft).to_be_focused()
            assert "998877665544" in draft.input_value()
            page.keyboard.insert_text("Ví Ánh Trăng")
            assert "Ví Ánh Trăng" in draft.input_value()
            assert not any(url.startswith("/api/khach/chat/") for url in posts)
        finally:
            browser.close()


if __name__ == "__main__":
    run()
