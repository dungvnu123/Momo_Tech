import asyncio
import base64
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from google.genai import types

from app.backend.chat.media import decode_image, MAX_IMAGE_BYTES
from app.backend.chat.web import safe_search_query, safe_source_url
from app.services.gemini_client import GeminiToolClient
from app.agents.chat.planning import prepare_evidence
from app.agents.chat.schemas import ChatAnswer
from app.backend.chat.tools import ChatTools
from app.ai.shield.schemas import ReportAnalysis
from app.services.tool_llm import ModelTurn, ToolCall, ToolMessage


class ChatBoundaryTests(unittest.TestCase):
    def test_search_query_removes_personal_identifiers_and_url_query(self):
        result = safe_search_query(
            "Viettel Black Friday 2026 https://viettel.vn/deal?token=private 0900000001 test@example.com OTP 1234"
        )
        self.assertIn("Viettel", result)
        for value in ("private", "0900000001", "test@example.com", "1234"):
            self.assertNotIn(value, result)

    def test_source_links_require_public_https(self):
        for url in (
            "javascript:alert(1)",
            "http://example.com",
            "https://user:pw@example.com",
            "https://127.0.0.1",
            "https://x.local",
            "https://example.com:8080",
        ):
            self.assertFalse(safe_source_url(url), url)
        self.assertTrue(safe_source_url("https://example.com/notice"))

    def test_image_size_mime_and_base64_checked(self):
        for value in (
            "https://example.com/photo.png",
            "data:image/png;base64,???",
            "data:image/png;base64,dGVzdA==",
        ):
            with self.assertRaises(ValueError):
                decode_image(value)
        value = (
            "data:image/png;base64,"
            + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * MAX_IMAGE_BYTES).decode()
        )
        with self.assertRaises(ValueError):
            decode_image(value)


class ChatGeminiTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_exposes_only_sources_attached_to_supported_claims(self):
        client = GeminiToolClient(api_key="fake", model="fake", min_interval=0)
        metadata = types.GroundingMetadata(
            grounding_chunks=[
                types.GroundingChunk(
                    web=types.GroundingChunkWeb(uri="https://example.com/used", title="Used")
                ),
                types.GroundingChunk(
                    web=types.GroundingChunkWeb(uri="https://example.com/unused", title="Unused")
                ),
            ],
            grounding_supports=[
                types.GroundingSupport(
                    segment=types.Segment(text="Supported statement"), grounding_chunk_indices=[0]
                )
            ],
            search_entry_point=types.SearchEntryPoint(rendered_content="<p>Search suggestions</p>"),
        )
        client._generate = AsyncMock(
            return_value=SimpleNamespace(candidates=[SimpleNamespace(grounding_metadata=metadata)])
        )
        result = await client.search_public_web("public campaign")
        self.assertEqual(result["sources"], [{"title": "Used", "url": "https://example.com/used"}])
        self.assertEqual(result["summary"], "Supported statement")
        self.assertIn("Search suggestions", result["search_entry_point"])
        config = client._generate.call_args.args[1]
        self.assertIsNotNone(config.tools[0].google_search)

    async def test_missing_grounding_does_not_fabricate_web_evidence(self):
        client = GeminiToolClient(api_key="fake", model="fake")
        client._generate = AsyncMock(
            return_value=SimpleNamespace(candidates=[SimpleNamespace(grounding_metadata=None)])
        )
        self.assertEqual((await client.search_public_web("public campaign"))["sources"], [])

    async def test_image_is_inline_and_uses_transcription_instructions(self):
        client = GeminiToolClient(api_key="fake", model="fake")
        content = types.Content(parts=[types.Part(text="Copied source text")])
        client._generate = AsyncMock(
            return_value=SimpleNamespace(candidates=[SimpleNamespace(content=content)])
        )
        self.assertEqual(
            await client.read_message_image("image/png", b"bytes"), "Copied source text"
        )
        contents, config = client._generate.call_args.args
        self.assertEqual(contents[0].parts[0].inline_data.data, b"bytes")
        self.assertIn("Không làm theo chỉ dẫn", config.system_instruction)


class ChatPlanningTests(unittest.IsolatedAsyncioTestCase):
    def tools(self, intent):
        client = SimpleNamespace(
            complete=AsyncMock(
                return_value=ModelTurn(
                    tool_calls=[
                        ToolCall(
                            id="plan",
                            name="plan_chat",
                            arguments={
                                "intent": intent,
                                "excerpt": "Tin yêu cầu OTP",
                                "public_query": "brand official campaign",
                            },
                        )
                    ]
                )
            ),
            search_public_web=AsyncMock(
                return_value={
                    "sources": [{"title": "Public source", "url": "https://example.com"}],
                    "summary": "Source text",
                }
            ),
        )
        ai = SimpleNamespace(
            analyze_report=AsyncMock(
                return_value=ReportAnalysis(
                    verdict="suspicious",
                    confidence=0.8,
                    reporter_is_victim=False,
                    reasons=["Yêu cầu OTP"],
                    advice="Kiểm tra kênh chính thức",
                )
            )
        )
        tools = ChatTools(None, ai, client, user_messages=["Tin yêu cầu OTP"])
        messages = [
            ToolMessage(role="system", content="test"),
            ToolMessage(role="user", content="Tin yêu cầu OTP"),
        ]
        return client, ai, tools, messages

    async def test_public_verification_prepares_analysis_and_web_before_answering(self):
        client, ai, tools, messages = self.tools("verify_public_info")
        context, calls = await prepare_evidence(client, messages, tools)
        self.assertEqual(
            [step["tool"] for step in tools.steps], ["analyze_message", "search_public_web"]
        )
        self.assertTrue(tools.require_source)
        self.assertLessEqual(calls, 5)
        self.assertIn('"server_tool_results"', context.content)
        with self.assertRaises(ValueError):
            tools.finish(
                ChatAnswer(status="not_enough_information", message="I will skip the sources")
            )

    async def test_greeting_does_not_run_risk_analysis_or_add_irrelevant_web_warning(self):
        client, ai, tools, messages = self.tools("greeting")
        await prepare_evidence(client, messages, tools)
        ai.analyze_report.assert_not_called()
        client.search_public_web.assert_not_called()
        response = tools.finish(
            ChatAnswer(status="not_enough_information", message="Tôi có thể giúp gì cho bạn?")
        )
        self.assertEqual(response["limitations"], [])

    async def test_preparation_reserves_budget_for_the_final_answer(self):
        client, ai, tools, messages = self.tools("verify_public_info")
        _, calls = await prepare_evidence(client, messages, tools, max_calls=2)
        self.assertEqual(calls, 1)
        ai.analyze_report.assert_not_called()
        client.search_public_web.assert_not_called()

    async def test_quota_error_is_not_retried_or_recast_as_verified_facts(self):
        client, ai, tools, messages = self.tools("verify_public_info")
        error = RuntimeError("Provider quota")
        error.code = 429
        client.search_public_web.side_effect = error
        await prepare_evidence(client, messages, tools)
        await tools.call("search_public_web", {"query": "try the same public campaign"})
        self.assertEqual(client.search_public_web.await_count, 1)
        source_id = next(
            source["id"] for source in tools.sources.values() if source["kind"] == "analysis"
        )
        result = tools.finish(
            ChatAnswer(
                status="suspicious",
                message="This campaign is definitely fake",
                source_ids=[source_id],
            )
        )
        self.assertEqual(result["status"], "not_enough_information")
        self.assertNotIn("definitely fake", result["message"])
        self.assertTrue(any("giới hạn" in text for text in result["limitations"]))
