import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from pydantic import BaseModel

from app.ai.common.runner import AIOutputError, StructuredRunner
from app.services.llm_errors import ModelResponseFormatError
from app.services.tool_llm import ModelTurn, ToolCall


class Output(BaseModel):
    verdict: str
    source: str


def output(name="classify", source="A  B"):
    return ModelTurn(tool_calls=[ToolCall(id="result", name=name, arguments={"verdict": "scam", "source": source})])


class StructuredResponseRepairTests(unittest.IsolatedAsyncioTestCase):
    def client(self, *responses):
        return SimpleNamespace(ensure_ready=Mock(), complete=AsyncMock(side_effect=responses))

    async def run_analysis(self, runner):
        def validate(result):
            if result.source != "A  B":
                raise ValueError("Source must match the exact input")
        return await runner.run("classify", "Return the grounded analysis", {"text": "A  B\nTiếng Việt"}, Output, validate)

    async def test_missing_output_tool_is_repaired_once_with_compact_feedback(self):
        client = self.client(ModelTurn(text="Plain text is not structured output"), output())
        runner = StructuredRunner(client)
        result = await self.run_analysis(runner)
        self.assertEqual(result.verdict, "scam")
        self.assertEqual(runner.model_calls, 2)
        sent = client.complete.call_args_list[-1].args[0]
        self.assertEqual(json.loads(sent[1].content), {"text": "A  B\nTiếng Việt"})
        self.assertNotIn('": ', sent[1].content)
        self.assertEqual(json.loads(sent[-1].content)["required_tool"], "classify")
        self.assertNotIn("Plain text is not structured output", "".join(message.content for message in sent))

    async def test_wrong_output_tool_or_malformed_provider_json_is_repaired_once(self):
        for first in (output(name="other_tool"), ModelResponseFormatError("Malformed tool arguments")):
            with self.subTest(first=type(first).__name__):
                client = self.client(first, output())
                self.assertEqual((await self.run_analysis(StructuredRunner(client))).source, "A  B")
                self.assertEqual(client.complete.await_count, 2)

    async def test_repeated_format_failure_stops_after_two_calls(self):
        for responses in (
            (ModelTurn(text="bad"), ModelTurn(text="still bad")),
            (ModelResponseFormatError("bad"), ModelResponseFormatError("still bad")),
        ):
            client = self.client(*responses)
            with self.assertRaises(AIOutputError):
                await self.run_analysis(StructuredRunner(client))
            self.assertEqual(client.complete.await_count, 2)

    async def test_format_retry_keeps_grounding_validation_and_has_no_third_attempt(self):
        client = self.client(ModelTurn(text="bad"), output(source="invented"), output())
        with self.assertRaisesRegex(AIOutputError, "grounding"):
            await self.run_analysis(StructuredRunner(client))
        self.assertEqual(client.complete.await_count, 2)

    async def test_provider_failure_or_truncated_output_is_not_retried(self):
        for error in (RuntimeError("Provider unavailable"), ValueError("DeepSeek response is incomplete or blocked"), TimeoutError("timed out")):
            client = self.client(error, output())
            with self.assertRaises(type(error)):
                await self.run_analysis(StructuredRunner(client))
            self.assertEqual(client.complete.await_count, 1)
