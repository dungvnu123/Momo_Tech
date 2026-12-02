import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.backend.integration.whatif import explain_what_if
from app.backend.evidence.robustness import what_if
from app.services.tool_llm import ModelTurn, ToolCall


class SnapshotTools:
    ids = ["A"]
    definitions = [{"name": "read_case_snapshot", "description": "snapshot", "parameters": {"type": "object"}}]

    def assessment_scope(self, *_):
        return ["A"]

    def call(self, name, arguments):
        return {"ok": True, "tool": name, "data": {
            "app_ids": ["A"], "technical_profiles": [{"record_id": "technical_snapshot:A", "app_id": "A",
                                                        "adverse_signals": ["suspicious_ekyc"]}],
            "application_summaries": [], "reports": [],
            "coverage": {"report_analysis": {"complete": True}},
        }}


class ExplanationClient:
    def __init__(self, fail=False):
        self.fail = fail
        self.history = []

    def ensure_ready(self):
        pass

    async def complete(self, messages, definitions):
        self.history.append(copy.deepcopy(messages))
        if self.fail:
            raise RuntimeError("provider failed")
        context = next(json.loads(m.content)["evidence_context"] for m in messages
                       if m.content.startswith('{"evidence_context"'))
        source = next(iter(context["records"].values()))["sources"][0]
        evidence = {"claim": "Còn dấu hiệu eKYC cần xác minh.", "source": source,
                    "record_ids": ["technical_snapshot:A"]}
        case = {"verdict": "inconclusive", "confidence": 0.3, "members": [], "victims": [],
                "summary": "Sau khi bỏ dấu hiệu chung IP, chưa đủ thông tin để xác định vai trò.",
                "benign_explanation": "Cần kiểm tra thêm phiên eKYC.", "evidence": [evidence],
                "cluster_assessment": {"level": "insufficient_data", "reason": "Cần xác minh thêm.",
                                       "evidence": [evidence]},
                "application_assessments": [{"app_id": "A", "role": "undetermined", "reason": "Thiếu căn cứ riêng.",
                                             "evidence": [evidence], "missing_information": ["Xác minh eKYC."]}]}
        return ModelTurn(tool_calls=[ToolCall(id="finish", name="submit_case", arguments=case)])


class WhatIfIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.alert = {"alert_id": "AL1", "cluster_id": "C1", "ts": "2026-11-01T09:00:00", "app_ids": ["A"]}
        self.whatif = {"app_ids": ["A"], **what_if(["ekyc", "ip_block"], 0, ["A"], {}, "ip")}
        self.base = {"summary": "PRIVATE OLD IP 198.51.100.23", "application_assessments": [
            {"app_id": "A", "role": "suspected_participant"}]}

    async def collect(self, adapter):
        return [event async for event in explain_what_if(adapter, self.alert, self.whatif, self.base, "V1")]

    async def test_unconfigured_provider_returns_rule_result_without_database_writes(self):
        adapter = SimpleNamespace(ready=lambda: False)
        events = await self.collect(adapter)
        result = events[-1]["case"]
        self.assertEqual((result["mode"], result["base_version_id"], result["as_of"]),
                         ("rule", "V1", self.alert["ts"]))
        self.assertEqual(result["application_comparisons"][0]["after_role"], "undetermined")
        self.assertNotIn("version_id", result)

    async def test_agent_reads_filtered_tools_and_compares_roles_without_persisting(self):
        client = ExplanationClient()
        adapter = SimpleNamespace(ready=lambda: True, client=client, store=object())
        with patch("app.backend.integration.whatif.BackendAgentTools", return_value=SnapshotTools()) as factory:
            events = await self.collect(adapter)
        self.assertEqual(factory.call_args.kwargs, {"whatif": self.whatif})
        result = events[-1]["case"]
        self.assertEqual(result["mode"], "deepseek")
        comparison = result["application_comparisons"][0]
        self.assertEqual((comparison["before_role"], comparison["after_role"]), ("suspected_participant", "undetermined"))
        self.assertEqual(result["independent_evidence"][0]["record_ids"], ["technical_snapshot:A"])
        self.assertNotIn("198.51.100.23", repr(client.history))
        self.assertNotIn("version_id", result)

    async def test_failed_provider_falls_back_to_rules(self):
        adapter = SimpleNamespace(ready=lambda: True, client=ExplanationClient(fail=True), store=object())
        with patch("app.backend.integration.whatif.BackendAgentTools", return_value=SnapshotTools()):
            result = (await self.collect(adapter))[-1]["case"]
        self.assertEqual((result["mode"], result["status"]), ("rule", "completed"))
        self.assertTrue(result["fallback_reason"])
