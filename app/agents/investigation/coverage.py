"""Bounded continuation of the same Agent; retain only independently validated assessments."""

import json
from time import monotonic
from uuid import uuid4

from .assessments import validate_assessments
from .schemas import CaseSubmission, InvestigationResult
from .workflow import validate_submission


def namespace_result(result, prefix):
    result = result.model_copy(deep=True)
    mapping = {step.tool_call_id: prefix + step.tool_call_id for step in result.steps}

    def rewrite(value):
        if isinstance(value, dict):
            return {
                k: mapping.get(v, v)
                if k in {"source", "source_read", "tool_call_id"} and isinstance(v, str)
                else rewrite(v)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [rewrite(item) for item in value]
        return value

    result.case = CaseSubmission.model_validate(rewrite(result.case.model_dump()))
    for step in result.steps:
        step.result = rewrite(step.result)
        step.tool_call_id = mapping[step.tool_call_id]
    return result


def assessed(case):
    return {a.app_id: a for a in case.application_assessments if a.assessment_status == "assessed"}


async def continue_assessments(agent, app_id, context):
    from app.tools import GraphTools

    tools = agent.tools_factory() if agent.tools_factory else GraphTools(agent.database)
    scope = list(
        tools.assessment_scope(app_id.removeprefix("app:"), context.metadata.get("cluster_id"))
    )
    if not 1 <= len(scope) <= 100 or len(scope) != len(set(scope)):
        raise ValueError("Assessment scope must contain 1..100 distinct applications")
    started = monotonic()
    parent_run_id = uuid4().hex
    yield "started", {"run_id": parent_run_id, "app_id": app_id.removeprefix("app:")}
    root = None
    attempts, successful = [], 0
    known = {}
    stop = "pass_limit"
    all_steps, turns = [], 0
    for index in range(agent.max_assessment_passes):
        remaining = agent.timeout_seconds - (monotonic() - started)
        if remaining <= 0:
            stop = "timeout"
            break
        focus = [identifier for identifier in scope if identifier not in known][:8]
        if not focus:
            stop = "complete"
            break
        prefix = "" if index == 0 else f"pass{index + 1}_{uuid4().hex[:8]}:"
        yield (
            "coverage_progress",
            {
                "run_id": parent_run_id,
                "pass": index + 1,
                "focus_app_ids": focus,
                "assessed": len(known),
                "scope_size": len(scope),
            },
        )
        result = None
        async for event, data in agent._single_pass_events(
            app_id, context, tools=tools, focus=focus, timeout_budget=remaining
        ):
            if event == "done":
                result = InvestigationResult.model_validate(data)
            elif event != "started":
                data = {**data, "run_id": parent_run_id, "assessment_pass": index + 1}
                if prefix and event == "tool_result":
                    result_data = data["result"].get("data", {})
                    namespaced_result = {**data["result"], "tool_call_id": prefix + data["tool_call_id"]}
                    if isinstance(result_data.get("source_read"), str):
                        namespaced_result["data"] = {**result_data, "source_read": prefix + result_data["source_read"]}
                    data = {
                        **data,
                        "tool_call_id": prefix + data["tool_call_id"],
                        "result": namespaced_result,
                    }
                yield event, data
        if result is None:
            raise RuntimeError("Assessment pass did not finish")
        if prefix:
            result = namespace_result(result, prefix)
        if root is None:
            root = result.model_copy(deep=True)
        all_steps.extend(result.steps)
        turns += result.model_turns
        attempts.append(
            {
                "run_id": result.run_id,
                "status": result.status,
                "tool_calls": len(result.steps),
                "focus_app_ids": focus,
                "reason": result.reason,
            }
        )
        if result.status != "completed":
            stop = "initial_failed" if index == 0 else "supplement_failed"
            break
        successful += 1
        if index and result.case.cluster_assessment.level != root.case.cluster_assessment.level:
            stop = "conflicting_cluster_assessment"
            break
        additions = {
            key: value
            for key, value in assessed(result.case).items()
            if (index == 0 or key in focus) and key not in known
        }
        candidate = root.case.model_copy(deep=True)
        combined = {**known, **additions}
        candidate.application_assessments = list(combined.values())
        try:
            candidate = validate_submission(candidate.model_dump(), all_steps)
            candidate = validate_assessments(candidate, all_steps, scope, required=True)
            if hasattr(tools, "validate_case"):
                tools.validate_case(candidate, all_steps)
        except ValueError:
            root.case = CaseSubmission(
                verdict="inconclusive",
                confidence=0,
                benign_explanation="Các lượt đánh giá cần được đối chiếu lại trước khi kết luận.",
                missing_information=["Assessment merge failed source/attribution validation"],
            )
            root.status, root.reason = "failed", "assessment_merge_rejected"
            known = {}
            stop = "merge_rejected"
            break
        root.case = candidate
        known = combined
        if len(known) == len(scope):
            stop = "complete"
            break
        if not additions:
            stop = "no_progress"
            break
    if root is None:
        raise RuntimeError("No assessment pass completed")
    root.steps, root.model_turns = all_steps, turns
    root.run_id = parent_run_id
    scope_truncated = bool(getattr(tools, "alert", {}).get("context", {}).get("scope_truncated"))
    scope_truncated |= any(
        step.result.get("data", {}).get("coverage", {}).get("cohort_truncated", False)
        for step in all_steps
        if step.name in {"cluster_money_flow", "read_case_snapshot"} and step.result.get("ok")
    )
    root.assessment_coverage = {
        "scope_size": len(scope),
        "scope_truncated": scope_truncated,
        "assessed": len(known),
        "unassessed_app_ids": [key for key in scope if key not in known],
        "passes_attempted": len(attempts),
        "passes_completed": successful,
        "max_passes": agent.max_assessment_passes,
        "max_tool_calls_per_pass": agent.max_tool_calls,
        "tool_calls": len(all_steps),
        "elapsed_seconds": round(monotonic() - started, 3),
        "stop_reason": stop,
        "attempts": attempts,
    }
    yield "done", json.loads(root.model_dump_json())
