"""Localized prompts retain the original protocol, constraints and repair behavior."""
import copy
import hashlib
import json
import unittest

from app.agents.investigation.agent import InvestigationAgent
from app.agents.investigation.context import READ_EVIDENCE, evidence_context, model_messages
from app.agents.investigation.schemas import ToolStep, submit_definition
from app.agents.investigation.prompt_resources import MESSAGES, PROMPTS
from app.services.tool_llm import ModelTurn, ToolCall, ToolMessage
from app.types.schemas import AgentContext


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def schema_structure(value):
    if isinstance(value, dict):
        return {key: schema_structure(item) for key, item in value.items() if key != "description"}
    if isinstance(value, list):
        return [schema_structure(item) for item in value]
    return value


def call(identifier, name, arguments):
    return ToolCall(id=identifier, name=name, arguments=arguments)


def candidate(**changes):
    return {"verdict": "benign", "confidence": 0.6, "members": [], "victims": [],
            "evidence": [{"claim": "Fixture evidence", "source": "read-1"}],
            "benign_explanation": "Fixture alternative", **changes}


class MemoryTools:
    definitions = [{"name": "get_application", "description": "Fixture read", "parameters": {
        "type": "object", "properties": {"app_id": {"type": "string"}}, "required": ["app_id"]}}]

    def call(self, name, arguments):
        return {"ok": True, "tool": name, "data": {"application": {"app_id": arguments["app_id"]}}}

    def assessment_scope(self, app_id, cluster_id=None):
        return ["A"]


class CapturingClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def ensure_ready(self):
        pass

    async def complete(self, messages, definitions):
        self.requests.append({"messages": [message.model_dump(mode="json") for message in messages],
                              "tools": copy.deepcopy(definitions)})
        return next(self.responses)


async def capture(*, cluster=None, focus=None, repair=None, assessments=False):
    responses = [ModelTurn(tool_calls=[call("read-1", "get_application", {"app_id": "A"})])]
    if repair == "mixed":
        responses[0].tool_calls.append(call("mixed", "submit_case", candidate()))
    elif repair == "schema":
        responses.append(ModelTurn(tool_calls=[call("invalid", "submit_case", candidate(confidence=2))]))
    elif repair == "role":
        responses.append(ModelTurn(tool_calls=[call("invalid", "submit_case", candidate(verdict="fraud_ring"))]))
    responses.append(ModelTurn(tool_calls=[call("finish", "submit_case", candidate())]))
    client = CapturingClient(responses)
    agent = InvestigationAgent(client, tools_factory=MemoryTools, require_assessments=assessments,
                               max_tool_calls=1 if assessments else 12)
    context = AgentContext(metadata={"cluster_id": cluster} if cluster else {})
    result = None
    async for event, data in agent._single_pass_events("A", context, focus=focus):
        if event == "done":
            result = data
    return client.requests, result


class InvestigationPromptResourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_initial_requests_keep_ids_newlines_and_vietnamese_budget_guidance(self):
        application = "Điều tra hồ sơ app_id=A."
        cluster = application + "\nCụm ứng viên được cung cấp: cluster_id=C1."
        focus_note = "\nLượt này đánh giá riêng các hồ sơ trên; vẫn phải đọc tổng hợp TOÀN BỘ cụm để đánh giá cụm và đối chiếu từng hồ sơ."
        expected = {"application": application, "cluster": cluster,
                    "focus": cluster + '\nassessment_focus_app_ids=["A", "B"]' + focus_note,
                    "assessment": cluster + '\nassessment_focus_app_ids=["A"]' + focus_note}
        for name, options in (("application", {}), ("cluster", {"cluster": "C1"}),
                              ("focus", {"cluster": "C1", "focus": ["A", "B"]}),
                              ("assessment", {"cluster": "C1", "focus": ["A"], "assessments": True})):
            requests, result = await capture(**options)
            messages = requests[0]["messages"]
            self.assertEqual(messages[1]["content"], expected[name], name)
            self.assertEqual([message["role"] for message in messages], ["system", "user", "user", "system"])
            remaining = 1 if options.get("assessments") else 12
            self.assertIn(f"Ngân sách còn {remaining} lần gọi công cụ", messages[-1]["content"])
            self.assertIn("submit_case", messages[-1]["content"])
            self.assertNotIn("tool call", messages[-1]["content"])
            if options.get("assessments"):
                raw = (PROMPTS.parent / "assessment_prompt.md").read_text(encoding="utf-8")
                self.assertTrue(messages[0]["content"].endswith("\n\n" + raw))
            if not options.get("assessments"):
                self.assertEqual(result["status"], "completed")

    async def test_vietnamese_repair_guidance_preserves_successful_workflow_and_error_codes(self):
        for kind in ("mixed", "schema", "role"):
            requests, result = await capture(repair=kind)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["case"]["verdict"], "benign")
            self.assertEqual(result["case"]["evidence"][0]["source"], "read-1")
            feedback = result["steps"][1]["result"]["error"]
            if kind == "mixed":
                self.assertEqual(feedback["code"], "submit_must_be_alone")
                self.assertIn("Gọi submit_case RIÊNG", feedback["message"])
                self.assertIn("công cụ", feedback["message"])
                self.assertEqual(len(requests), 2)
            else:
                self.assertEqual(feedback["code"], "invalid_case")
                self.assertIn("Sửa các trường", feedback["message"])
                self.assertEqual(len(requests), 3)
                if kind == "schema":
                    self.assertEqual(feedback["fields"][0]["field"], "confidence")
                    self.assertEqual(feedback["fields"][0]["code"], "less_than_equal")
                else:
                    self.assertIn(MESSAGES["fraud_requires_members"], feedback["fields"][0]["message"])

    def test_submit_and_read_schemas_keep_original_structure_and_limits(self):
        # Baselines came from the original schemas, excluding only localized descriptions.
        self.assertEqual(digest(schema_structure(submit_definition())),
                         "e102a32d823a2f1afbce459692b228aa3c6f0d2d2dbe4e7f3054073974d697b7")
        self.assertEqual(digest(schema_structure(READ_EVIDENCE)),
                         "af155e82ca1282459fc6ee505fa19ab4b63b7ee284996d3c82c66c053f8a4466")
        schema = submit_definition()["parameters"]
        self.assertIn("không phải xác suất", schema["properties"]["confidence"]["description"])
        self.assertIn("không được trùng", schema["properties"]["victims"]["description"])
        self.assertIn("không truy vấn dữ liệu mới hay tương lai", READ_EVIDENCE["description"])

    def test_omitted_evidence_is_not_treated_as_safe_and_budget_remains_structured(self):
        step = ToolStep(tool_call_id="read-1", name="get_application", result={"ok": True,
                        "data": {"application": {"app_id": "A", "detail": "x" * 1000}}})
        context = evidence_context([step], focus=["A"], max_chars=100)
        state = {"messages": [ToolMessage(role="system", content="Fixture system"),
                              ToolMessage(role="user", content="Fixture user")], "steps": [step], "app_id": "A"}
        messages = model_messages(state, remaining=2, context=context)
        self.assertTrue(context["context_budget_exceeded"])
        self.assertIn("bằng chứng chính xác vẫn được giữ nguyên", context["context_budget_note"])
        self.assertIn("Thiếu chi tiết không phải bằng chứng an toàn", context["instructions"])
        self.assertIn("get_read_evidence(source,app_ids,record_type,offset,limit)", context["instructions"])
        self.assertEqual(json.loads(messages[2].content), {"evidence_context": context})
        self.assertIn("Ngân sách còn 2 lần gọi công cụ", messages[3].content)
        self.assertIn("thiếu dữ liệu chọn inconclusive", messages[3].content)

    def test_authored_catalog_is_vietnamese_and_keeps_victim_and_attribution_safeguards(self):
        self.assertEqual(len(MESSAGES), 42)
        for key, text in MESSAGES.items():
            self.assertRegex(text, r"[^\x00-\x7f]", key)
        self.assertIn("không gán suspected_participant", MESSAGES["protect_possible_victim"])
        self.assertIn("tự báo bị hại", MESSAGES["protect_self_reported_victim"])
        self.assertIn("bản ghi thuộc đúng hồ sơ", MESSAGES["application_record_attribution"])
        self.assertIn("thành công trong chính phiên này", MESSAGES["case_source_required"])
        assessment = (PROMPTS.parent / "assessment_prompt.md").read_text(encoding="utf-8")
        self.assertIn("Không gán suspected_participant cho protected_victim_app_ids", assessment)
        self.assertIn("120 phút", assessment)
        self.assertIn(">=80%", assessment)
        self.assertIn("verdict cũ có thể inconclusive", assessment)
        self.assertIn("để members=[]", assessment)
