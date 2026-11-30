import json

from pydantic import ValidationError

from app.services.tool_llm import ToolMessage

from .schemas import ChatPlan
from .prompts import TOOL_DESCRIPTIONS, load_chat_prompt


async def prepare_evidence(client, messages, tools, *, max_calls=6):
    planned = await client.complete(
        [ToolMessage(role="system", content=load_chat_prompt("planning")), *messages[1:]],
        [
            {
                "name": "plan_chat",
                "description": TOOL_DESCRIPTIONS["plan_chat"],
                "parameters": ChatPlan.model_json_schema(),
            }
        ],
    )
    current = tools.user_messages[-1]
    try:
        if len(planned.tool_calls) != 1 or planned.tool_calls[0].name != "plan_chat":
            raise ValueError("Missing plan")
        plan = ChatPlan.model_validate(planned.tool_calls[0].arguments)
    except (ValidationError, ValueError):
        plan = ChatPlan(intent="analyze_message", excerpt=current[:2000])
    results, calls = [], 1
    tools.intent = plan.intent
    tools.web_requested = plan.intent == "verify_public_info"
    checking = plan.intent in {"analyze_message", "verify_public_info"} or tools.has_image
    if checking and calls + 1 < max_calls:
        excerpt = plan.excerpt.strip()
        if not excerpt or not any(excerpt in message for message in tools.user_messages):
            excerpt = current[:2000]
        analysis = await tools.call("analyze_message", {"text": excerpt})
        results.append(analysis)
        calls += 1
        for key in list(dict.fromkeys(analysis.get("indicators", [])))[:2]:
            if calls + 1 >= max_calls:
                break
            results.append(await tools.call("lookup_indicator", {"key": key}))
            calls += 1
    if plan.intent == "verify_public_info" and plan.public_query and calls + 1 < max_calls:
        results.append(await tools.call("search_public_web", {"query": plan.public_query}))
        calls += 1
    tools.require_source = checking and bool(tools.sources)
    context = ToolMessage(
        role="user",
        content=json.dumps(
            {
                "server_tool_results": results,
                "intent": plan.intent,
            },
            ensure_ascii=False,
        ),
    )
    return context, calls
