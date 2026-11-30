import copy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from app.agents.chat.agent import ChatAgent
from app.agents.chat.prompts import TOOL_DESCRIPTIONS, load_chat_prompt
from app.agents.chat.schemas import ChatAnswer, ChatPlan
from app.services.tool_llm import ModelTurn, ToolCall
from app.tools import GraphTools
from app.tools.cluster_summary import LIMITATIONS, summarize_money
from app.tools.graph_tools import ERRORS
from app.tools.schemas import DESCRIPTIONS, INPUTS


class ChatPromptAssetTests(unittest.IsolatedAsyncioTestCase):
    async def test_planning_answer_and_repair_use_external_text_without_extra_model_turns(self):
        responses = [
            ModelTurn(tool_calls=[ToolCall(id="plan", name="plan_chat", arguments={"intent": "greeting"})]),
            ModelTurn(tool_calls=[ToolCall(id="invalid", name="submit_answer", arguments={"status": "not_enough_information"})]),
            ModelTurn(tool_calls=[ToolCall(id="valid", name="submit_answer", arguments={"status": "not_enough_information", "message": "answer"})]),
        ]
        captured = []

        async def complete(messages, definitions):
            captured.append(copy.deepcopy((messages, definitions)))
            return responses.pop(0)

        client = SimpleNamespace(ensure_ready=Mock(), complete=AsyncMock(side_effect=complete))
        tools = SimpleNamespace(
            definitions=lambda: [], user_messages=["hello"], has_image=False, sources={}, steps=[],
            finish=lambda answer: answer.model_dump(), fallback=Mock(), call=AsyncMock(),
        )
        with patch.dict(TOOL_DESCRIPTIONS, {"plan_chat": "Chỉ dẫn lập kế hoạch từ tệp", "submit_answer": "Chỉ dẫn trả lời từ tệp"}), \
                patch("app.agents.chat.agent.load_chat_prompt", wraps=load_chat_prompt) as load_repair:
            result = await ChatAgent(client).chat("hello", history=[], tools=tools)
        self.assertEqual(result["message"], "answer")
        self.assertEqual(client.complete.await_count, 3)
        self.assertEqual(captured[0][1], [{"name": "plan_chat", "description": "Chỉ dẫn lập kế hoạch từ tệp", "parameters": ChatPlan.model_json_schema()}])
        self.assertEqual(captured[1][1], [{"name": "submit_answer", "description": "Chỉ dẫn trả lời từ tệp", "parameters": ChatAnswer.model_json_schema()}])
        repair = json.loads(captured[2][0][-1].content)
        self.assertEqual(repair["error"], load_chat_prompt("schema_repair"))
        self.assertFalse(repair["ok"])
        self.assertEqual(repair["fields"], [{"field": "message", "code": "missing"}])
        load_repair.assert_called_once_with("schema_repair")
        tools.call.assert_not_awaited()
        tools.fallback.assert_not_called()


class GraphPromptAssetTests(unittest.TestCase):
    def test_external_graph_description_keeps_tool_names_and_parameter_schemas(self):
        with patch.dict(DESCRIPTIONS, {"neighbors": "Chỉ dẫn đọc đồ thị từ tệp"}):
            definitions = GraphTools("unused-prompt-assets.db").definitions
        self.assertEqual([definition["name"] for definition in definitions], list(INPUTS))
        self.assertEqual(next(item["description"] for item in definitions if item["name"] == "neighbors"), "Chỉ dẫn đọc đồ thị từ tệp")
        self.assertEqual({item["name"]: item["parameters"] for item in definitions}, {name: model.model_json_schema() for name, model in INPUTS.items()})

    def test_external_limitations_preserve_computed_evidence(self):
        with patch.dict(LIMITATIONS, {"ownership": "Giới hạn quyền sở hữu từ tệp", "coverage": "Giới hạn phạm vi từ tệp"}):
            result = summarize_money([{"app_id": "A", "record_id": "source-A", "amount": 100}], [], [])
        self.assertEqual(result["limitations"], ["Giới hạn quyền sở hữu từ tệp", "Giới hạn phạm vi từ tệp"])
        self.assertEqual(result["totals"]["loan_amount"], 100)
        self.assertEqual(result["totals"]["transfer_amount"], 0)
        self.assertEqual(result["app_ids"], ["A"])

    def test_model_descriptions_and_evidence_limitations_use_vietnamese(self):
        descriptions = [item["description"] for item in GraphTools("unused-prompt-assets.db").definitions]
        messages = [*descriptions, *TOOL_DESCRIPTIONS.values(), *LIMITATIONS.values(), load_chat_prompt("schema_repair")]
        for message in messages:
            self.assertRegex(message, r"[À-ỹ]")
            self.assertNotRegex(message, r"\b(Read|Supply|Aggregate|Follow|Paginate|Counts|schema)\b")

    def test_graph_error_feedback_uses_vietnamese_with_unchanged_codes(self):
        tools = GraphTools("unused-prompt-assets.db")
        with patch("app.tools.graph_tools.AIStore") as store:
            responses = [tools.call("unknown", {}), tools.call("get_application", {})]
            store.assert_not_called()
        expected = ["unknown_tool", "invalid_arguments"]
        for error, code in ((KeyError("missing"), "not_found"),
                            (FileNotFoundError("unavailable"), "storage_unavailable"),
                            (ValueError("invalid"), "invalid_data")):
            with patch("app.tools.graph_tools.AIStore", side_effect=error) as store:
                responses.append(tools.call("get_application", {"app_id": "A"}))
                store.assert_called_once()
            expected.append(code)
        self.assertEqual([result["error"]["code"] for result in responses], expected)
        for result, code in zip(responses, expected):
            self.assertEqual(set(result), {"ok", "tool", "error"})
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"], {"code": code, "message": ERRORS[code]})
            self.assertRegex(result["error"]["message"], r"[À-ỹ]")


if __name__ == "__main__":
    unittest.main()
