import asyncio
import copy
import json
import unittest

from app.agents.chat.context import history_messages
from app.agents.investigation import InvestigationAgent
from app.agents.investigation.assessments import observed_records
from app.agents.investigation.context import (evidence_context, model_messages, read_evidence,
    visible_record_sources, validate_visible_evidence)
from app.agents.investigation.schemas import ToolStep, CaseSubmission
from app.agents.investigation.coverage import namespace_result
from app.agents.investigation.schemas import InvestigationResult
from app.services.tool_llm import ModelTurn, ToolCall, ToolMessage


def read(source="read-1", *, value=900, extra=""):
    return ToolStep(tool_call_id=source, name="read_case_snapshot", result={
        "ok": True, "tool": "read_case_snapshot", "data": {
            "app_ids": ["A"], "coverage": {"as_of": "2026-11-30T09:00:00", "report_analysis": {"complete": True}},
            "totals": {"transfer_amount": value}, "protected_victim_app_ids": ["A"],
            "application_summaries": [{"record_id": "apps:A", "app_id": "A", "amount": value, "detail": extra}],
        },
    })


class InvestigationContextTests(unittest.TestCase):
    def test_relation_evidence_is_attributed_to_endpoints_and_can_be_reopened(self):
        record = {"record_id": "application_relation:shared_device:A:B", "app_ids": ["A", "B"],
                  "relation_type": "shared_device", "source_refs": ["apps:A", "apps:B"]}
        step = ToolStep(tool_call_id="relations", name="related_applications", result={
            "ok": True, "data": {"application_relations": [record], "readable_app_ids": ["A", "B"]}})
        memory = evidence_context([step])
        self.assertEqual(observed_records(step.result["data"]), {record["record_id"]: {"A", "B"}})
        self.assertIn(("relations", record["record_id"]), visible_record_sources(memory))
        result = read_evidence([step], {"source": "relations", "record_type": "application_relations", "app_ids": ["B"]})
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["retrieved_records"][0]["record"], record)
        self.assertFalse(read_evidence([step], {"source": "relations", "app_ids": ["C"]})["ok"])

    def test_duplicate_records_are_sent_once_without_changing_full_audit(self):
        steps = [read(), read("read-2")]
        original = copy.deepcopy(steps)
        context = evidence_context(steps)
        self.assertEqual(len(context["records"]), 1)
        record = next(iter(context["records"].values()))
        self.assertEqual(record["sources"], ["read-1", "read-2"])
        self.assertEqual(record["record"], steps[0].result["data"]["application_summaries"][0])
        self.assertEqual(context["reads"][0]["sources"], ["read-1", "read-2"])
        self.assertEqual(steps, original)

    def test_conflicting_record_versions_are_not_silently_overwritten(self):
        context = evidence_context([read(), read("read-2", value=800)])
        self.assertEqual(len(context["records"]), 2)
        self.assertEqual({item["record"]["amount"] for item in context["records"].values()}, {800, 900})

    def test_equivalent_key_order_and_empty_evidence_are_preserved(self):
        first, second = read(), read("read-2")
        original = second.result["data"]["application_summaries"][0]
        second.result["data"]["application_summaries"][0] = dict(reversed(list(original.items())))
        first.result["data"]["reports"] = []
        second.result["data"]["reports"] = []
        memory = evidence_context([first, second])
        self.assertEqual(len(memory["records"]), 1)
        self.assertEqual(len(memory["reads"]), 1)
        self.assertEqual(memory["reads"][0]["data"]["reports"], [])

    def test_explicit_oversized_record_is_readable_after_reopening(self):
        first = read(extra="Exact source data " * 2000)
        result = read_evidence([first], {"source": "read-1", "record_ids": ["apps:A"], "limit": 1})
        reopened = ToolStep(tool_call_id="reopen", name="get_read_evidence", result=result)
        memory = evidence_context([first, reopened], max_chars=1500)
        self.assertTrue(memory["context_budget_exceeded"])
        self.assertEqual(next(iter(memory["records"].values()))["record"], first.result["data"]["application_summaries"][0])
        self.assertIn(("reopen", "apps:A"), visible_record_sources(memory))

    def test_direct_application_can_be_reopened_by_application_id(self):
        step = ToolStep(tool_call_id="app", name="get_application", result={"ok": True, "data": {"application": {"app_id": "A", "amount": 9}}})
        result = read_evidence([step], {"source": "app", "app_ids": ["A"]})
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["original_data"], step.result["data"])
        self.assertFalse(read_evidence([step], {"source": "app", "app_ids": ["B"]})["ok"])

    def test_supplement_namespaces_retrieval_provenance(self):
        first = read()
        reopened = ToolStep(tool_call_id="reopen", name="get_read_evidence", result=read_evidence([first], {"source": "read-1"}))
        result = InvestigationResult(run_id="run", app_id="A", conversation_id="chat", status="completed",
            case=CaseSubmission(verdict="inconclusive", confidence=0, benign_explanation="Chưa đủ dữ liệu"), steps=[first, reopened], model_turns=1)
        result = namespace_result(result, "pass2:")
        self.assertEqual(result.steps[1].result["data"]["source_read"], "pass2:read-1")

    def test_staff_reviews_are_bounded_retrievable_and_do_not_mutate_ledger(self):
        step = read()
        step.result["data"]["staff_reviews"] = [
            {"record_id": "case_reviews:" + str(index), "reason": "Review reason " * 100}
            for index in range(50)
        ]
        memory = evidence_context([step], max_chars=5000)
        self.assertLessEqual(len(json.dumps(memory, ensure_ascii=False, separators=(",", ":"))), 5000)
        self.assertIn(("read-1", "case_reviews:0"), visible_record_sources(memory))
        response = read_evidence([step], {"source": "read-1", "record_ids": ["case_reviews:49"], "record_type": "staff_reviews"})
        row = response["data"]["retrieved_records"][0]["record"]
        self.assertEqual(row, step.result["data"]["staff_reviews"][-1])
        row["reason"] = "Changed caller-owned response"
        self.assertNotEqual(row, step.result["data"]["staff_reviews"][-1])

    def test_omitted_detail_can_be_reopened_from_exact_original_source(self):
        steps = [read(extra="Exact source data " * 2000)]
        context = evidence_context(steps, max_chars=1500)
        self.assertFalse(context["details_complete"])
        self.assertEqual(context["protected_victim_app_ids"], ["A"])
        self.assertEqual(context["reads"][0]["data"]["totals"], {"transfer_amount": 900})
        self.assertEqual(context["reads"][0]["data"]["coverage"]["as_of"], "2026-11-30T09:00:00")
        response = read_evidence(steps, {"source": "read-1", "record_ids": ["apps:A"]})
        self.assertTrue(response["ok"])
        self.assertEqual(response["data"]["retrieved_records"][0]["record"], steps[0].result["data"]["application_summaries"][0])
        self.assertEqual(observed_records(response["data"]), {"apps:A": {"A"}})

    def test_read_retrieval_rejects_invented_or_failed_sources_and_bad_paging(self):
        failed = read("failed")
        failed.result["ok"] = False
        for args in (
            {"source": "outside"}, {"source": "failed"},
            {"source": "read-1", "record_ids": ["apps:someone_else"]},
            {"source": "read-1", "limit": 100}, {"source": "read-1", "offset": -1},
            {"source": "read-1", "sql": "SELECT *"},
        ):
            with self.subTest(args=args):
                self.assertFalse(read_evidence([read(), failed], args)["ok"])

    def test_unindexed_rows_are_preserved_and_hidden_records_cannot_ground_claims(self):
        step = read(extra="full detail " * 2000)
        step.result["data"]["reports"] = [{"report_id": "R1", "reporter_is_victim": True}]
        memory = evidence_context([step], max_chars=1600)
        self.assertEqual(memory["reads"][0]["data"]["reports"], step.result["data"]["reports"])
        case = CaseSubmission(verdict="inconclusive", confidence=0.2, benign_explanation="Cần kiểm tra",
            evidence=[{"claim": "Claim about omitted detail", "source": "read-1", "record_ids": ["apps:A"]}])
        with self.assertRaisesRegex(ValueError, "bị lược"):
            validate_visible_evidence(case, [step], visible_record_sources(memory))
        full = evidence_context([step], max_chars=100000)
        validate_visible_evidence(case, [step], visible_record_sources(full))

    def test_large_record_index_is_bounded_and_filter_retrieval_stays_complete(self):
        step = read()
        rows = [{"record_id": "apps:A" + str(index), "app_id": "A" + str(index), "detail": "source " * 100}
                for index in range(100)]
        step.result["data"]["application_summaries"] = rows
        step.result["data"]["app_ids"] = [row["app_id"] for row in rows]
        memory = evidence_context([step], focus=["A99"], max_chars=5000)
        self.assertLessEqual(len(json.dumps(memory, ensure_ascii=False, separators=(",", ":"))), 5000)
        self.assertLess(len(memory["reads"][0]["records"]), 100)
        self.assertEqual(memory["reads"][0]["record_count"], 100)
        response = read_evidence([step], {"source": "read-1", "app_ids": ["A99"], "record_type": "application_summaries"})
        self.assertEqual(response["data"]["retrieved_records"][0]["record"], rows[-1])

    def test_model_keeps_static_rules_and_request_but_does_not_replay_old_payloads(self):
        state = {"app_id": "A", "messages": [
            ToolMessage(role="system", content="Immutable rules"), ToolMessage(role="user", content="Read A"),
            ToolMessage(role="assistant", content="Old output " * 10000),
        ], "steps": [read()]}
        first = model_messages(state, remaining=10)
        second = model_messages(state, remaining=9)
        self.assertEqual(first[:3], second[:3])
        self.assertEqual(first[0].content, "Immutable rules")
        self.assertNotIn("Old output", "".join(message.content for message in second))
        self.assertIn("read-1", second[2].content)
        self.assertIn("9", second[-1].content)

    def test_historical_sources_are_deduplicated_with_original_ids_and_text(self):
        source = {"id": "source-1", "title": "Exact  source text", "records": [{"n_reports": 2}]}
        content = json.dumps({"message": "Giữ nguyên  hai dấu cách", "sources": [source]}, ensure_ascii=False)
        messages = history_messages([("user", "Tin OTP"), ("assistant", content), ("user", "Còn tin này?"), ("assistant", content)])
        catalog = json.loads(messages[-1].content)["historical_source_catalog"]
        self.assertEqual(catalog, [source])
        for index in (1, 3):
            value = json.loads(messages[index].content)
            self.assertEqual(value["source_catalog_ids"], ["source-1"])
            self.assertEqual(value["message"], "Giữ nguyên  hai dấu cách")


class SnapshotPrefetchTests(unittest.IsolatedAsyncioTestCase):
    async def test_snapshot_allows_one_model_call_and_keeps_verifiable_full_steps(self):
        class Tools:
            definitions = [{"name": "read_case_snapshot", "description": "Read", "parameters": {"type": "object"}}]
            def assessment_scope(self, app_id, cluster_id=None):
                return ["A"]
            def call(self, name, arguments):
                data = read().result
                data["data"]["protected_victim_app_ids"] = []
                return data

        class Client:
            calls = 0
            def ensure_ready(self):
                pass
            async def complete(self, messages, definitions):
                self.calls += 1
                memory = next(json.loads(m.content)["evidence_context"] for m in messages if '"evidence_context"' in m.content)
                source = memory["reads"][0]["sources"][0]
                evidence = {"claim": "Hồ sơ đã được đọc; cần xác minh vai trò", "source": source, "record_ids": ["apps:A"]}
                arguments = {
                    "verdict": "inconclusive", "confidence": 0.3, "benign_explanation": "Chưa có căn cứ về ý định",
                    "cluster_assessment": {"level": "insufficient_data", "reason": "Cần xác minh thêm", "evidence": [evidence]},
                    "application_assessments": [{"app_id": "A", "role": "undetermined", "reason": "Cần thông tin về ý định", "evidence": [evidence], "missing_information": ["Lời kể của khách"]}],
                }
                return ModelTurn(tool_calls=[ToolCall(id="finish", name="submit_case", arguments=arguments)])

        model = Client()
        result = await InvestigationAgent(model, tools_factory=Tools, require_assessments=True).investigate("A")
        self.assertEqual(result.status, "completed")
        self.assertEqual(model.calls, 1)
        self.assertEqual([step.name for step in result.steps], ["read_case_snapshot", "submit_case"])
        self.assertEqual(result.case.application_assessments[0].evidence[0].source, result.steps[0].tool_call_id)


if __name__ == "__main__":
    unittest.main()
