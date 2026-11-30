import json
import unittest

from app.agents.investigation import InvestigationAgent
from app.types.schemas import AgentContext
from test_investigation import turn
from test_cluster_assessments import assessment_case


class ScopeTools:
    def __init__(self, count):
        self.ids = [f"A{i:03}" for i in range(count)]

    def assessment_scope(self, app_id, cluster_id=None):
        return self.ids

    @property
    def definitions(self):
        return [
            {
                "name": "cluster_money_flow",
                "description": "Read full scope",
                "parameters": {"type": "object"},
            }
        ]

    def call(self, name, args):
        return {
            "ok": True,
            "tool": name,
            "data": {
                "app_ids": self.ids,
                "application_summaries": [
                    {"app_id": app, "record_id": "applications:" + app} for app in self.ids
                ],
                "coverage": {"report_analysis": {"complete": True}},
            },
        }


class FocusClient:
    def __init__(self, *, fail_after=None, empty_after=None, conflict_after=None):
        self.passes = 0
        self.fail_after, self.empty_after, self.conflict_after = (
            fail_after,
            empty_after,
            conflict_after,
        )

    def ensure_ready(self):
        pass

    async def complete(self, messages, definitions):
        reads = next(json.loads(m.content)["evidence_context"]["reads"] for m in messages if '"evidence_context"' in m.content)
        if not reads:
            self.passes += 1
            if self.fail_after is not None and self.passes > self.fail_after:
                raise RuntimeError("Simulated provider outage")
            return turn("scope", "cluster_money_flow", {})
        request = next(m.content for m in messages if m.role == "user")
        focus = json.loads(request.split("assessment_focus_app_ids=", 1)[1].splitlines()[0])
        case = assessment_case()
        case["application_assessments"] = []
        if self.empty_after is None or self.passes <= self.empty_after:
            for app in focus:
                row = assessment_case(app=app, record_id="applications:" + app)[
                    "application_assessments"
                ][0]
                case["application_assessments"].append(row)
        if self.conflict_after is not None and self.passes > self.conflict_after:
            case["cluster_assessment"]["level"] = "no_pattern_observed"
        return turn("finish", "submit_case", case)


class AssessmentCoverageTests(unittest.IsolatedAsyncioTestCase):
    async def run_scope(self, count=20, passes=3, client=None):
        tools = ScopeTools(count)
        agent = InvestigationAgent(
            client or FocusClient(),
            tools_factory=lambda: tools,
            require_assessments=True,
            max_assessment_passes=passes,
        )
        return await agent.investigate(
            tools.ids[0], AgentContext(metadata={"cluster_id": "cluster"})
        )

    async def test_three_passes_cover_twenty_with_unique_verifiable_tool_ids(self):
        result = await self.run_scope()
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.assessment_coverage["assessed"], 20)
        self.assertEqual(result.assessment_coverage["stop_reason"], "complete")
        self.assertEqual(result.assessment_coverage["passes_attempted"], 3)
        ids = [s.tool_call_id for s in result.steps]
        self.assertEqual(len(ids), len(set(ids)))
        for item in result.case.application_assessments:
            self.assertEqual(item.assessment_status, "assessed")
            self.assertEqual(item.verification_status, "unverified")
            self.assertTrue(all(e.source in ids for e in item.evidence))
        self.assertLessEqual(len(result.steps), 3 * 12)

    async def test_pass_limit_leaves_remaining_explicitly_unassessed(self):
        result = await self.run_scope(passes=2)
        self.assertEqual(result.assessment_coverage["assessed"], 16)
        self.assertEqual(len(result.assessment_coverage["unassessed_app_ids"]), 4)
        self.assertEqual(result.assessment_coverage["stop_reason"], "pass_limit")
        self.assertEqual(
            sum(a.assessment_status == "not_assessed" for a in result.case.application_assessments),
            4,
        )

    async def test_supplement_failure_does_not_discard_valid_initial_assessments(self):
        result = await self.run_scope(client=FocusClient(fail_after=1))
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.assessment_coverage["assessed"], 8)
        self.assertEqual(result.assessment_coverage["stop_reason"], "supplement_failed")

    async def test_no_progress_stops_without_guessing_roles(self):
        result = await self.run_scope(client=FocusClient(empty_after=1))
        self.assertEqual(result.assessment_coverage["assessed"], 8)
        self.assertEqual(result.assessment_coverage["stop_reason"], "no_progress")
        self.assertTrue(all(a.role == "undetermined" for a in result.case.application_assessments))

    async def test_report_coverage_description_does_not_interrupt_terminal_result(self):
        class ReportTools(ScopeTools):
            @property
            def definitions(self):
                return super().definitions + [{"name": "reports_mentioning", "description": "Read reports",
                                                "parameters": {"type": "object"}}]

            def call(self, name, args):
                if name == "reports_mentioning":
                    return {"ok": True, "tool": name, "data": {"reports": [],
                            "coverage": "Stored report assessments; annotations may be simulated."}}
                return super().call(name, args)

        class ReportClient(FocusClient):
            async def complete(self, messages, definitions):
                reads = next(json.loads(m.content)["evidence_context"]["reads"] for m in messages if '"evidence_context"' in m.content)
                if len(reads) == 1:
                    return turn("reports", "reports_mentioning", {})
                return await super().complete(messages, definitions)

        tools = ReportTools(1)
        agent = InvestigationAgent(ReportClient(), tools_factory=lambda: tools,
                                   require_assessments=True, max_assessment_passes=1)
        events = [item async for item in agent._events(tools.ids[0], AgentContext())]
        self.assertEqual(events[-1][0], "done")
        self.assertEqual(events[-1][1]["status"], "completed")
        self.assertEqual(events[-1][1]["assessment_coverage"]["assessed"], 1)
        self.assertFalse(events[-1][1]["assessment_coverage"]["scope_truncated"])

    async def test_truncated_money_cohort_is_reported_in_terminal_coverage(self):
        class TruncatedTools(ScopeTools):
            def call(self, name, args):
                result = super().call(name, args)
                result["data"]["coverage"]["cohort_truncated"] = True
                return result

        tools = TruncatedTools(1)
        agent = InvestigationAgent(FocusClient(), tools_factory=lambda: tools, require_assessments=True)
        result = await agent.investigate(tools.ids[0])
        self.assertEqual(result.status, "completed")
        self.assertTrue(result.assessment_coverage["scope_truncated"])

    async def test_conflicting_cluster_claims_do_not_silently_replace_original(self):
        result = await self.run_scope(client=FocusClient(conflict_after=1))
        self.assertEqual(result.case.cluster_assessment.level, "suspicious")
        self.assertEqual(
            result.assessment_coverage["stop_reason"], "conflicting_cluster_assessment"
        )
        self.assertEqual(result.assessment_coverage["assessed"], 8)

    def test_invalid_pass_limits_rejected(self):
        for value in (0, 14, True):
            with self.assertRaises(ValueError):
                InvestigationAgent(FocusClient(), max_assessment_passes=value)

    async def test_stream_has_one_parent_run_and_reports_scope_limit(self):
        tools = ScopeTools(10)
        tools.alert = {"context": {"scope_truncated": True}}
        agent = InvestigationAgent(
            FocusClient(),
            tools_factory=lambda: tools,
            require_assessments=True,
            max_assessment_passes=2,
        )
        events = [item async for item in agent._events(tools.ids[0], AgentContext())]
        self.assertEqual(events[0][0], "started")
        parent = events[-1][1]["run_id"]
        self.assertTrue(all(data["run_id"] == parent for _, data in events))
        self.assertEqual(sum(event == "started" for event, _ in events), 1)
        self.assertTrue(events[-1][1]["assessment_coverage"]["scope_truncated"])
