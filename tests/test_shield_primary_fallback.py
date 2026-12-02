"""DeepSeek is authoritative on unverified Shield messages; offline coverage of both entry points."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
from fastapi import FastAPI

from app.ai.common.runner import AIOutputError
from app.ai.shield.schemas import ReportAnalysis
from app.backend.http.shield import analyze_with_fallback, register
from app.backend.integration import BackendAI
from app.backend.knowledge.reports import report_view
from app.backend.wallet.decisions import ai_report


class ShieldPrimaryFallbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.service = SimpleNamespace(analyze_report=AsyncMock())
        self.client = SimpleNamespace(ensure_ready=Mock())
        self.adapter = BackendAI(self.service, self.client, store=None)
        self.wallet = SimpleNamespace(adapter=self.adapter)

    async def analyze_both(self, text):
        return [await analyze_with_fallback(self.adapter, text),
                await ai_report(self.wallet, text, verified=False)]

    def assert_inconclusive(self, result):
        self.assertEqual(result["verdict"], "inconclusive")
        self.assertEqual(result.get("assessment_status"), "inconclusive")
        self.assertIsNone(result["confidence"])
        feedback = " ".join([*result["reasons"], result["advice"]]).lower()
        self.assertTrue(result["advice"].strip())
        self.assertRegex(feedback, r"chưa (?:thể |đủ [^.]{1,35})?kết luận")
        self.assertNotIn("khớp mẫu tin chính thức", feedback)
        self.assertNotIn("không thấy dấu hiệu yêu cầu chuyển tiền", feedback)

    async def test_valid_deepseek_result_is_used_without_running_rules(self):
        text = "Không truy cập đường dẫn được gửi qua tin nhắn lạ."
        model = ReportAnalysis(verdict="safe", confidence=.79, reporter_is_victim=False,
                               reasons=["Lời nhắc phòng tránh lừa đảo."], advice="Kiểm tra qua ứng dụng chính thức.")
        self.service.analyze_report.return_value = model
        expected = report_view(model)
        with patch("app.backend.mock_ai.analyze_report") as rules:
            results = await self.analyze_both(text)
        rules.assert_not_called()
        self.assertEqual(self.service.analyze_report.await_count, 2)
        for result in results:
            self.assertEqual(result, expected)

    async def test_provider_or_output_failure_abstains_on_weak_and_safe_rule_matches(self):
        examples = (
            (TimeoutError("timeout"), "Hẹn gặp ở sảnh chiều nay."),
            (AIOutputError("invalid output"), "Cảm ơn quý khách đã thanh toán."),
            (AIOutputError("invalid output"), "Có thể xác minh lịch hẹn trước khi đến."),
        )
        for error, text in examples:
            self.service.analyze_report.side_effect = error
            for result in await self.analyze_both(text):
                with self.subTest(error=type(error).__name__, text=text, mode=result["mode"]):
                    self.assert_inconclusive(result)

    async def test_without_a_configured_ai_both_modes_abstain_on_unknown_messages(self):
        self.client.ensure_ready.side_effect = RuntimeError("unconfigured")
        for result in await self.analyze_both("Mã phiếu trên hóa đơn là mã tra cứu."):
            self.assert_inconclusive(result)
        self.service.analyze_report.assert_not_awaited()

    async def test_contextual_warning_survives_a_provider_failure(self):
        self.service.analyze_report.side_effect = TimeoutError("timeout")
        for result in await self.analyze_both("Họ bảo muốn rút tiền thì phải nạp thêm tiền."):
            self.assertIn(result["verdict"], {"suspicious", "scam"})
            self.assertNotEqual(result.get("assessment_status"), "inconclusive")
            self.assertIn("dừng", result["advice"].lower())

    async def test_verified_wallet_channel_uses_its_existing_authenticated_sender_check(self):
        result = await ai_report(self.wallet, "Đã nhận lại hồ sơ của quý khách.", verified=True)
        self.service.analyze_report.assert_not_awaited()
        self.assertEqual(result["mode"], "kênh xác thực")
        self.assertEqual(result["verdict"], "safe")
        self.assertNotEqual(result.get("assessment_status"), "inconclusive")

    async def test_staff_route_corroboration_respects_inconclusive_and_preserves_existing_ai_history_behavior(self):
        app = FastAPI()
        register(app, Mock(), self.adapter, {})
        account = "001234567891"
        body = {"text": f"Đây là số được ghi trên giấy ACB {account}."}
        memory = [{"id": account, "recipient_label": f"ACB {account}",
                   "labels": ["Nhân viên đã xác minh là tài khoản lừa đảo"]}]
        self.service.analyze_report.return_value = ReportAnalysis(
            verdict="safe", confidence=.8, reporter_is_victim=False,
            reasons=["Chỉ nêu số trên giấy."], advice="Đối chiếu người nhận qua kênh chính thức.")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            scenarios = [(TimeoutError("timeout"), [], "inconclusive"),
                         (TimeoutError("timeout"), memory, "suspicious"),
                         (None, [], "suspicious")]
            for error, graph, expected in scenarios:
                self.service.analyze_report.side_effect = error
                with self.subTest(failed=bool(error), verified=bool(graph)), \
                        patch("app.backend.http.shield.report_history_count", return_value=2), \
                        patch("app.backend.http.shield.graph_memory", return_value=graph):
                    response = await client.post("/api/shield/analyze", json=body)
                    self.assertEqual(response.status_code, 200, response.text)
                    result = response.json()
                    self.assertEqual(result["times_reported"], 2)
                    self.assertEqual(result["verdict"], expected)
                    if expected == "inconclusive":
                        self.assert_inconclusive(result)
                    else:
                        self.assertNotEqual(result.get("assessment_status"), "inconclusive")
