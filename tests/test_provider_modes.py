import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.ai.realtime.source import report_analysis
from app.ai.shield.schemas import ReportAnalysis
from app.agents.chat.schemas import ChatAnswer
from app.backend.chat.tools import ChatTools
from app.backend.integration import BackendAI
from app.backend.knowledge.reports import report_view
from app.backend.wallet.decisions import ai_report, ai_transfer


class ModelResultTests(unittest.IsolatedAsyncioTestCase):
    def client(self):
        return SimpleNamespace(ensure_ready=Mock())

    async def test_deepseek_saved_report_is_reused_without_another_model_call(self):
        client = self.client()
        analysis = ReportAnalysis(
            verdict="safe", confidence=0.7, reporter_is_victim=False,
            reasons=["No money request"], advice="Check the official channel",
        )
        saved = report_view(analysis)
        self.assertEqual(saved["mode"], "deepseek")
        service = SimpleNamespace(analyze_report=AsyncMock())
        result = await report_analysis(
            service, client, {"analysis": json.dumps(saved), "raw_text": "Hello"}
        )
        self.assertEqual(result, analysis)
        service.analyze_report.assert_not_called()
        client.ensure_ready.assert_not_called()

    async def test_wallet_and_chat_identify_model_results(self):
        client = self.client()
        adapter = SimpleNamespace(
            client=client, analyze_report=AsyncMock(return_value={"mode": "deepseek"})
        )
        result = await ai_report(SimpleNamespace(adapter=adapter), "Hello", False)
        self.assertEqual(result["mode"], "deepseek")
        tools = ChatTools(None, None, client, user_messages=["Hello"])
        answer = tools.finish(
            ChatAnswer(status="not_enough_information", message="Please share the message")
        )
        self.assertEqual(answer["mode"], "deepseek")

    async def test_wallet_rule_escalation_is_distinct_from_model_decision(self):
        adapter = SimpleNamespace(
            client=self.client(),
            check_transfer=AsyncMock(return_value={
                "decision": "warn", "reasons": ["New recipient"],
                "message_for_customer": "Check the recipient", "mode": "deepseek",
            }),
        )
        rule = {"decision": "hold", "reasons": ["Known report"],
                "message_for_customer": "Wait for verification"}
        with patch("app.backend.wallet.decisions.ai.check_transfer", return_value=rule):
            result = await ai_transfer(SimpleNamespace(adapter=adapter), {})
        self.assertEqual(result["decision"], "hold")
        self.assertEqual(result["mode"], "deepseek + luật nâng mức")

    def test_only_completed_model_results_update_last_success(self):
        adapter = BackendAI(None, self.client(), None)
        for result in ({"mode": "mock"}, {"mode": "deepseek", "status": "failed"}):
            adapter._mark(result)
            self.assertIsNone(adapter.last_success_at)
        adapter._mark({"mode": "deepseek", "status": "completed"})
        self.assertIsNotNone(adapter.last_success_at)
