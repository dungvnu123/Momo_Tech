"""Hypothesis explanations use filtered tools and never persist a case or a review."""
import json
from pathlib import Path

from app.agents.investigation import InvestigationAgent
from app.agents.investigation.schemas import Evidence
from app.agents.investigation.whatif import ApplicationComparison, WhatIfExplanation
from app.backend.agent_tools import BackendAgentTools
from app.types.schemas import AgentContext
from app.utils import render_prompt


class WhatIfAgent(InvestigationAgent):
    def __init__(self, *args, comparison, **kwargs):
        super().__init__(*args, **kwargs)
        self.comparison = comparison
        self.prompt_file = Path(__file__).resolve().parents[1] / "investigation_prompt.md"

    @property
    def system_prompt(self):
        prompt = Path(__file__).resolve().parents[2] / "agents/investigation/prompts/what_if.md"
        return super().system_prompt + "\n\n" + render_prompt(
            prompt, comparison_json=json.dumps(self.comparison, ensure_ascii=False))


def _before_roles(base_case):
    roles = {"suspected_participant", "possible_victim", "no_adverse_evidence", "undetermined"}
    return {row["app_id"]: row["role"] for row in (base_case or {}).get("application_assessments", [])
            if row.get("app_id") and row.get("role") in roles}


def explanation_result(data, whatif, base_case, base_version_id, as_of):
    """The existing agent has already validated source visibility and per-person attribution."""
    case = data["case"]
    before = _before_roles(base_case)
    assessed = {row["app_id"]: row for row in case.get("application_assessments", [])}
    comparisons = []
    proofs = list(case.get("evidence", []))
    if case.get("cluster_assessment"):
        proofs.extend(case["cluster_assessment"].get("evidence", []))
    for identifier in whatif["app_ids"][:100]:
        row = assessed.get(identifier)
        if row:
            proofs.extend(row.get("evidence", []))
        comparisons.append(ApplicationComparison(
            app_id=identifier, before_role=before.get(identifier, "undetermined"),
            after_role=row["role"] if row else "undetermined",
            reason=row["reason"] if row else "Phiên phân tích thử chưa đánh giá riêng hồ sơ này.",
            evidence=row.get("evidence", []) if row else []))
    independent, seen = [], set()
    for proof in proofs:
        parsed = Evidence.model_validate(proof)
        key = (parsed.source, tuple(parsed.record_ids), parsed.claim)
        if parsed.record_ids and key not in seen:
            independent.append(parsed)
            seen.add(key)
    missing = list(case.get("missing_information", []))
    for row in assessed.values():
        missing.extend(row.get("missing_information", []))
    missing.extend(whatif.get("questions", []))
    result = WhatIfExplanation(
        mode="deepseek", summary=case.get("summary") or case.get("benign_explanation") or whatif["after"]["reason"],
        what_if=whatif, base_version_id=base_version_id, as_of=as_of,
        independent_evidence=independent[:30], application_comparisons=comparisons,
        missing_information=list(dict.fromkeys(missing))[:30],
        tool_steps=data.get("steps", []), model_turns=data.get("model_turns", 0),
        assessment_coverage=data.get("assessment_coverage"))
    return result.model_dump(mode="json")


async def explain_what_if(self, alert, whatif, base_case=None, base_version_id=None):
    from app.backend.mock_ai.whatif import explain_what_if as rule_explanation

    fallback_reason = "not_configured"
    if self.ready():
        tools = BackendAgentTools(self.store, alert, whatif=whatif)
        if tools.ids:
            comparison = {"base_version_id": base_version_id, "as_of": alert["ts"],
                          "before_roles": _before_roles(base_case),
                          "before": whatif["before"], "after": whatif["after"],
                          "groups_after": whatif["groups_after"], "detached": whatif["detached"],
                          "benign": whatif["benign"], "questions": whatif["questions"]}
            agent = WhatIfAgent(self.client, comparison=comparison, tools_factory=lambda: tools,
                                require_assessments=True, max_assessment_passes=3,
                                operation_timeout=90, timeout_seconds=420)
            try:
                async for event, data in agent._events(tools.ids[0], AgentContext(metadata={"cluster_id": alert["cluster_id"]})):
                    if event == "tool_result":
                        yield {"type": "step", "tool": data["name"], "thought": "Kiểm tra bằng chứng còn lại sau khi bỏ IP.",
                               "result": json.dumps(data["result"], ensure_ascii=False)}
                    elif event == "model_step":
                        yield {"type": "step", "tool": None, "thought": "Đang kiểm tra giả thuyết.",
                               "result": ", ".join(data["requested_tools"])}
                    elif event == "done":
                        if data["status"] == "completed":
                            result = explanation_result(data, whatif, base_case, base_version_id, alert["ts"])
                            yield {"type": "case", "case": result}
                            return
                        fallback_reason = data.get("reason") or "incomplete"
            except Exception:
                fallback_reason = "explanation_failed"
        else:
            fallback_reason = "snapshot_empty"
    result = await rule_explanation(whatif, base_case)
    result.update(base_version_id=base_version_id, as_of=alert["ts"], fallback_reason=fallback_reason)
    yield {"type": "case", "case": result}
