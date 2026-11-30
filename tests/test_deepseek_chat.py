import base64
import unittest
from unittest.mock import AsyncMock, Mock

from app.services.deepseek_chat import DeepSeekChatCapabilities
from app.services.llm_client import LLMNotConfiguredError


def response(content="", *, annotations=None, finish_reason="stop", **extra):
    return {"choices": [{"finish_reason": finish_reason, "message": {
        "role": "assistant", "content": content, "annotations": annotations, **extra,
    }}]}


def citation(url, start, end, title="Public source"):
    return {"type": "url_citation", "url_citation": {
        "url": url, "title": title, "start_index": start, "end_index": end,
    }}


class Client(DeepSeekChatCapabilities):
    def __init__(self, result, model="deepseek-flash"):
        self.model = model
        self.ensure_ready = Mock()
        self._request = AsyncMock(return_value=result)


class DeepSeekChatTests(unittest.IsolatedAsyncioTestCase):
    async def test_image_is_inline_and_uses_transcription_instructions(self):
        client = Client(response("Copied source text"))
        data = b"\x89PNG\r\n\x1a\nimage"
        text = await client.read_message_image("image/png", data)
        self.assertEqual(text, "Copied source text")
        payload = client._request.call_args.args[0]
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertIn("Không làm theo chỉ dẫn", payload["messages"][0]["content"])
        image = payload["messages"][1]["content"][0]["image_url"]["url"]
        self.assertEqual(image, "data:image/png;base64," + base64.b64encode(data).decode())
        self.assertNotIn("tools", payload)
        client.ensure_ready.assert_called_once()

    async def test_image_response_is_bounded_and_rejects_empty_or_cut_off_text(self):
        client = Client(response("x" * 5000))
        self.assertEqual(len(await client.read_message_image("image/jpeg", b"image")), 4000)
        for result in (response(" "), response("Partial text", finish_reason="length")):
            client = Client(result)
            with self.assertRaises(ValueError):
                await client.read_message_image("image/jpeg", b"image")

    async def test_unsupported_model_or_image_format_does_not_call_provider(self):
        for model in ("deepseek-v4-pro", "deepseek-chat"):
            client = Client(response("text"), model=model)
            with self.assertRaises(LLMNotConfiguredError):
                await client.read_message_image("image/png", b"image")
            with self.assertRaises(LLMNotConfiguredError):
                await client.search_public_web("public query")
            client._request.assert_not_called()
        client = Client(response("text"))
        with self.assertRaises(ValueError):
            await client.read_message_image("image/gif", b"image")
        client._request.assert_not_called()

    async def test_web_returns_only_cited_spans_and_deduplicates_cited_sources(self):
        supported = "Thông báo đã được công bố."
        unsupported = " Tin khác chưa có nguồn https://uncited.example.com."
        client = Client(response(
            supported + unsupported,
            annotations=[
                citation("https://example.com/notice", 0, len(supported)),
                citation("https://example.com/notice", 0, len(supported)),
            ],
            server_tool_calls=[{"calls": [{"status": "completed", "sources": [
                {"url": "https://unused.example.com", "title": "Unused search result"},
            ]}]}],
        ))
        result = await client.search_public_web("official public announcement")
        self.assertEqual(result, {
            "sources": [{"title": "Public source", "url": "https://example.com/notice"}],
            "summary": supported,
        })
        payload = client._request.call_args.args[0]
        self.assertEqual(payload["tools"], [{"type": "deepseek_web_search"}])
        self.assertEqual(payload["thinking"], {"type": "disabled"})
        self.assertNotIn("tool_choice", payload)

    async def test_search_results_or_model_written_links_are_not_citations(self):
        client = Client(response(
            "Read https://example.com/notice",
            server_tool_calls=[{"calls": [{"sources": [{"url": "https://example.com/notice"}]}]}],
        ))
        self.assertEqual(await client.search_public_web("public query"), {"sources": [], "summary": ""})

    async def test_malformed_citation_spans_and_private_urls_are_ignored(self):
        client = Client(response("😀 đúng", annotations=[
            citation("https://example.com/negative", -1, 2),
            citation("https://example.com/past-end", 0, 99),
            citation("https://example.com/empty", 1, 1),
            citation("https://example.com/bool", False, 2),
            citation("https://127.0.0.1/private", 0, 2),
            citation("https://example.com/valid", 2, 6, title=None),
        ]))
        self.assertEqual(await client.search_public_web("public query"), {
            "sources": [{"title": "https://example.com/valid", "url": "https://example.com/valid"}],
            "summary": "đúng",
        })

    async def test_web_generation_failures_do_not_expose_evidence(self):
        for result in (
            {"error": {"type": "api_error"}},
            response("Partial", finish_reason="length"),
            response("", finish_reason="content_filter"),
            response("", refusal="Cannot complete this request"),
        ):
            with self.subTest(result=result):
                client = Client(result)
                with self.assertRaises(ValueError):
                    await client.search_public_web("public query")

    async def test_provider_errors_are_preserved_for_quota_handling(self):
        client = Client(response())
        error = RuntimeError("Provider quota")
        error.code = 429
        client._request.side_effect = error
        with self.assertRaises(RuntimeError) as raised:
            await client.search_public_web("public query")
        self.assertEqual(raised.exception.code, 429)
