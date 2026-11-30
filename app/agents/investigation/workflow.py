import asyncio
from typing import TypedDict

from langgraph.graph import END, StateGraph
from pydantic import ValidationError

from app.services.json_payload import compact_json
from app.services.tool_llm import ModelTurn, ToolMessage
from app.tools import GraphTools

from .schemas import CaseSubmission, ToolStep, submit_definition
from .assessments import validate_assessments
from .context import (READ_EVIDENCE, model_messages, read_evidence,
                      evidence_context, visible_record_sources, validate_visible_evidence)


class InvestigationState(TypedDict):
    app_id: str
    cluster_id: str | None
    messages: list[ToolMessage]
    tools: GraphTools
    calls: list
    steps: list[ToolStep]
    turns: int
    case: CaseSubmission | None
    reason: str | None
    events: list[dict]
    mixed_submit: bool
    focus: list[str]
    visible_record_sources: list


def known_applications(steps: list[ToolStep]) -> set[str]:
    identifiers = set()
    for step in steps:
        if not step.result.get("ok"):
            continue
        data = step.result.get("data", {})
        if data.get("app_id"):
            identifiers.add(data["app_id"])
        identifiers.update(data.get("app_ids", []))
        for report in data.get("reports", []):
            identifiers.update(report.get("reporter_app_ids", []))
        for record in (data.get("application", {}), data.get("record", {})):
            if record.get("app_id"):
                identifiers.add(record["app_id"])
        for node in data.get("nodes", []):
            if node.get("kind") == "Application":
                identifiers.add(node["node_id"].removeprefix("app:"))
    return identifiers


def validate_submission(arguments: dict, steps: list[ToolStep]) -> CaseSubmission:
    case = CaseSubmission.model_validate(arguments)
    sources = {step.tool_call_id for step in steps if step.result.get("ok") and step.name != "submit_case"}
    if any(evidence.source not in sources for evidence in case.evidence):
        raise ValueError("Evidence must reference a successful read in this run")
    if any(evidence.source not in sources for item in case.transaction_assessments for evidence in item.evidence):
        raise ValueError("Transaction evidence must reference a successful read in this run")
    if not (set(case.members) | set(case.victims)) <= known_applications(steps):
        raise ValueError("Case mentions an application not observed in tool data")
    protected = set()
    for step in steps:
        if not step.result.get("ok"):
            continue
        data = step.result.get("data", {})
        if data.get("victim_self_report_count", 0) > 0:
            protected.add(data.get("application", {}).get("app_id"))
        protected.update(data.get("protected_victim_app_ids", []))
        for row in data.get("application_summaries", []):
            if row.get("possible_victim_signal") or row.get("victim_self_report_count"):
                protected.add(row.get("app_id"))
        for report in data.get("reports", []):
            if report.get("reporter_is_victim"):
                protected.update(report.get("reporter_app_ids", []))
    if set(case.members) & protected:
        raise ValueError("An application with victim self-report evidence cannot be submitted as an offender; use victims or inconclusive pending review")
    return case


def create_workflow(client, *, max_tool_calls: int, operation_timeout: float, require_assessments=False):
    async def model_node(state: InvestigationState):
        remaining = max_tool_calls - len(state["steps"])
        finalizing = remaining == 1 or remaining <= 2 and bool(state["steps"])
        definitions = [submit_definition()] if finalizing else state["tools"].definitions + [READ_EVIDENCE, submit_definition()]
        context = evidence_context(state["steps"], focus=state.get("focus") or [state["app_id"]])
        messages = model_messages(state, remaining=remaining, context=context)
        response = await asyncio.wait_for(client.complete(messages, definitions), operation_timeout)
        response = ModelTurn.model_validate(response)
        ids = [call.id for call in response.tool_calls]
        previous = {step.tool_call_id for step in state["steps"]}
        reason = None
        if not ids:
            reason = "model_did_not_call_tool"
        elif len(set(ids)) != len(ids) or previous.intersection(ids):
            reason = "reused_tool_call_id"
        elif len(state["steps"]) + len(ids) > max_tool_calls:
            reason = "max_tool_calls_reached"
        elif finalizing and any(call.name != "submit_case" for call in response.tool_calls):
            reason = "max_tool_calls_reached"
        return {
            "messages": [*state["messages"], ToolMessage(role="assistant", content=response.text,
                                                       tool_calls=response.tool_calls,
                                                       provider_content=response.provider_content)],
            "calls": response.tool_calls, "turns": state["turns"] + 1, "reason": reason,
            "visible_record_sources": visible_record_sources(context),
            "mixed_submit": len(ids) > 1 and any(call.name == "submit_case" for call in response.tool_calls),
            "events": [{"event": "model_step", "data": {"turn": state["turns"] + 1,
                        "requested_tools": [call.name for call in response.tool_calls]}}],
        }

    async def tools_node(state: InvestigationState):
        messages, steps, events = list(state["messages"]), list(state["steps"]), []
        case = None
        call = state["calls"][0]
        if call.name == "submit_case" and state.get("mixed_submit"):
            result = {"ok": False, "tool": call.name, "error": {"code": "submit_must_be_alone",
                      "message": "Gọi submit_case RIÊNG ở lượt sau, sau khi đã đọc kết quả các tool vừa gọi."}}
        elif call.name == "submit_case":
            try:
                candidate = validate_submission(call.arguments, steps)
                scope = state["tools"].assessment_scope(state["app_id"], state.get("cluster_id")) if require_assessments else known_applications(steps)
                candidate = validate_assessments(candidate, steps, scope, required=require_assessments)
                validate_visible_evidence(candidate, steps, state.get("visible_record_sources", []))
                if hasattr(state["tools"], "validate_case"):
                    state["tools"].validate_case(candidate, steps)
                case = candidate
                result = {"ok": True, "tool": call.name, "data": {"accepted": True}}
            except ValidationError as error:
                result = {"ok": False, "tool": call.name, "error": {"code": "invalid_case",
                          "message": "Correct the listed fields to match submit_case schema",
                          "fields": [{"field": ".".join(map(str, item["loc"])), "code": item["type"], "message": item["msg"]}
                                     for item in error.errors(include_input=False, include_url=False)]}}
            except ValueError as error:
                result = {"ok": False, "tool": call.name,
                          "error": {"code": "invalid_case", "message": str(error)}}
            if not result["ok"]:
                result["available_evidence_sources"] = [
                    step.tool_call_id for step in steps if step.result.get("ok") and step.name != "submit_case"
                ]
                result["observed_app_ids"] = sorted(known_applications(steps))
        elif call.name == "get_read_evidence":
            result = read_evidence(steps, call.arguments)
        else:
            result = await asyncio.wait_for(
                asyncio.to_thread(state["tools"].call, call.name, call.arguments), operation_timeout,
            )
        result = {**result, "tool_call_id": call.id}
        step = ToolStep(tool_call_id=call.id, name=call.name, result=result)
        steps.append(step)
        messages.append(ToolMessage(role="tool", tool_call_id=call.id,
                                    content=compact_json(result)))
        events.append({"event": "tool_result", "data": step.model_dump(mode="json")})
        reason = "max_tool_calls_reached" if case is None and len(steps) >= max_tool_calls else None
        return {"messages": messages, "steps": steps, "case": case, "reason": reason,
                "calls": state["calls"][1:], "events": events}

    def after_model(state):
        return END if state["reason"] else "tools"

    def after_tools(state):
        if state["case"] is not None or state["reason"]:
            return END
        return "tools" if state["calls"] else "model"

    graph = StateGraph(InvestigationState)
    graph.add_node("model", model_node)
    graph.add_node("tools", tools_node)
    graph.set_entry_point("model")
    graph.add_conditional_edges("model", after_model)
    graph.add_conditional_edges("tools", after_tools)
    return graph.compile()
