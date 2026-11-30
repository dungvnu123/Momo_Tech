import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pydantic import BaseModel

from app.ai.common.runner import StructuredRunner
from app.ai.entities.service import _validate_entities
from app.ai.shield.indicators import validate_report
from app.backend.agent_tools import BackendAgentTools
from app.backend.chat.tools import ChatTools
from app.backend.evidence.rule_leads import rule_leads
from app.utils import load_prompt_catalog, render_prompt
from app.services.llm_errors import ModelResponseFormatError
from app.services.tool_llm import ModelTurn, ToolCall

ROOT = Path(__file__).resolve().parents[1]


class LocalizedOutput(BaseModel):
    value: int


class BackendPromptResourceTests(unittest.IsolatedAsyncioTestCase):
    def test_backend_tool_contract_and_victim_caveats_survive_localization(self):
        definitions = BackendAgentTools.__new__(BackendAgentTools).definitions
        names = [item["name"] for item in definitions]
        self.assertEqual(names, ["read_case_snapshot", "credit_profile", "get_case_reviews", "cluster_money_flow",
                                 "get_cluster", "get_application", "tech_profile", "money_flow", "reports_mentioning",
                                 "account_senders", "related_applications", "timeline", "get_transfer"])
        by_name = {item["name"]: item for item in definitions}
        self.assertEqual(by_name["read_case_snapshot"]["parameters"]["properties"]["limit"]["default"], 20)
        self.assertEqual(by_name["money_flow"]["parameters"]["properties"]["limit"]["maximum"], 50)
        self.assertEqual(by_name["related_applications"]["parameters"]["required"], ["app_id", "relation"])
        self.assertIn("không xác định người gian lận", by_name["credit_profile"]["description"])
        self.assertIn("không phải kết luận vai trò", by_name["related_applications"]["description"])
        self.assertIn("không phải bằng chứng giao dịch độc lập", by_name["get_case_reviews"]["description"])

    def test_chat_tool_names_schema_and_original_vietnamese_descriptions_are_preserved(self):
        definitions = ChatTools.definitions()
        self.assertEqual([item["name"] for item in definitions], ["analyze_message", "lookup_indicator", "search_public_web"])
        self.assertEqual([list(item["parameters"]["properties"]) for item in definitions], [["text"], ["key"], ["query"]])
        self.assertIn("không xác minh danh tính", definitions[0]["description"])
        self.assertIn("không đọc hồ sơ người khác", definitions[1]["description"])
        self.assertIn("không gửi dữ liệu cá nhân", definitions[2]["description"])

    def test_localized_rule_leads_still_protect_victims_and_only_propose_reads(self):
        apps = [{"app_id": identifier, "device_id": "shared", "ref1_phone": "reference"} for identifier in "ABC"]
        technical = [{"app_id": identifier, "record_id": "technical_snapshot:" + identifier,
                      "adverse_signals": ["new_sim", "new_device", "emulator"]} for identifier in "ABC"]
        transfers = [{"app_id": identifier, "record_id": "transfers:" + identifier,
                      "recipient_node_id": "recipient-one", "status": "done"} for identifier in "ABC"]
        victims = {identifier: {"possible_victim_signal": identifier == "C"} for identifier in "ABC"}
        result = rule_leads(apps, transfers, technical, victims)
        self.assertEqual({item["rule_id"] for item in result["items"]}, {
            "three_plus_adverse_technical", "shared_recipient_three_plus_senders", "shared_device", "shared_reference"})
        self.assertTrue(all("C" not in item["app_ids"] for item in result["items"]))
        self.assertTrue(all(item["source_record_ids"] and item["suggested_reads"] for item in result["items"]))
        self.assertTrue(all("role" not in item for item in result["items"]))
        self.assertIn("không gán nhãn vai trò", result["purpose"])
        self.assertIn("bảo vệ", result["purpose"])
        self.assertIn("chiếm ví", result["items"][0]["innocent_alternative"])

    def test_victim_guard_keeps_rejecting_accusations_with_vietnamese_feedback(self):
        tools = BackendAgentTools.__new__(BackendAgentTools)
        tools.review_snapshot = {"items": []}
        case = SimpleNamespace(members=["V"], application_assessments=[])
        with patch("app.backend.agent_tools.validate_case"), patch(
            "app.backend.agent_tools.protected_victim_ids", return_value={"V"}
        ), self.assertRaisesRegex(ValueError, "nạn nhân.*không phân loại"):
            tools.validate_case(case, [])

    def test_entity_and_indicator_grounding_constraints_are_kept_in_vietnamese(self):
        request = SimpleNamespace(pairs=[SimpleNamespace(pair_id="P", left=SimpleNamespace(dob="1990-01-01"),
                                                       right=SimpleNamespace(dob="1991-01-01"))])
        result = SimpleNamespace(decisions=[SimpleNamespace(pair_id="P", decision="same")])
        with self.assertRaisesRegex(ValueError, "ngày sinh khác nhau"):
            _validate_entities(result, request)
        result = SimpleNamespace(indicators=[SimpleNamespace(raw="invented")])
        with self.assertRaisesRegex(ValueError, "Chỉ báo 0.*nguyên văn"):
            validate_report(result, "nội dung nguồn")

    def test_templates_render_dynamic_data_once_and_catalogs_preserve_protocol_tokens(self):
        note = render_prompt(ROOT / "app/ai/realtime/prompts/snapshot_note.md", held_attempts=2, truncated=False,
                             credit_coverage={"observed": "{held_attempts}"})
        self.assertIn("held=2", note)
        self.assertIn("scope_truncated=False", note)
        self.assertIn("'{held_attempts}'", note)
        self.assertIn("chưa biết không đồng nghĩa rủi ro bằng không", note)
        feedback = load_prompt_catalog(ROOT / "app/backend/evidence/prompts/validation.json")
        self.assertIn("SIMO", feedback["unresolved_simo"])
        self.assertIn("review, warn hoặc hold thay vì allow", feedback["unresolved_simo"])
        self.assertIn("mock", feedback["hold_warning"])
        self.assertIn("ngân hàng", feedback["hold_warning"])

    async def test_structured_repairs_keep_full_input_schema_and_two_attempt_limit(self):
        accepted = ModelTurn(tool_calls=[ToolCall(id="accepted", name="classify", arguments={"value": 1})])
        invalid = ModelTurn(tool_calls=[ToolCall(id="invalid", name="classify", arguments={"value": -1})])
        for first in (ModelResponseFormatError("test-only"), ModelTurn(text="unstructured"), invalid):
            with self.subTest(first=type(first).__name__):
                captured = []
                class Client:
                    def ensure_ready(self):
                        pass

                    async def complete(self, messages, definitions):
                        captured.append(copy.deepcopy((messages, definitions)))
                        if len(captured) == 1:
                            if isinstance(first, Exception):
                                raise first
                            return first
                        return accepted

                def validate(value):
                    if value.value < 0:
                        raise ValueError("test-only")

                payload = {"text": "A  B\n{nguyen_van}", "ids": ["X", "Y"]}
                result = await StructuredRunner(Client()).run("classify", "Chỉ phân tích dữ liệu thử.", payload,
                                                              LocalizedOutput, validate)
                self.assertEqual(result.value, 1)
                self.assertEqual(len(captured), 2)
                self.assertEqual(json.loads(captured[0][0][1].content), payload)
                self.assertEqual(captured[0][0][0].content, "Chỉ phân tích dữ liệu thử.")
                self.assertEqual(captured[0][1][0]["name"], "classify")
                self.assertEqual(captured[0][1][0]["parameters"], LocalizedOutput.model_json_schema())
                self.assertIn("có cấu trúc", captured[0][1][0]["description"])
                feedback = json.loads(captured[1][0][-1].content)
                self.assertIn("error", feedback)
                self.assertTrue(any(word in feedback["error"] for word in ("công cụ", "nguồn")))
