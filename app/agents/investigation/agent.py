import asyncio
import logging
import json
from contextlib import aclosing
from pathlib import Path
from uuid import uuid4

from app.agents.base import BaseAgent, format_sse
from app.services.tool_llm import ToolMessage
from app.tools import GraphTools
from app.types.schemas import AgentContext, ChatResponse
from app.utils import render_prompt

from .prompt_resources import PROMPTS
from .schemas import CaseSubmission, InvestigationRequest, InvestigationResult, ToolStep
from .workflow import create_workflow

logger = logging.getLogger(__name__)


class InvestigationAgent(BaseAgent):
    agent_id = "investigation"
    name = "Thám tử"
    prompt_file = Path(__file__).with_name("prompt.md")

    def __init__(self, llm_client, *, database="data/graph.db", max_tool_calls=12,
                 timeout_seconds=180.0, operation_timeout=30.0, tools_factory=None, require_assessments=False,
                 max_assessment_passes=1):
        super().__init__(llm_client, timeout_seconds=timeout_seconds)
        if type(max_tool_calls) is not int or not 1 <= max_tool_calls <= 12:
            raise ValueError("max_tool_calls must be an integer from 1 to 12")
        if not 0 < operation_timeout <= timeout_seconds:
            raise ValueError("operation_timeout must be positive and within the total timeout")
        if type(max_assessment_passes) is not int or not 1 <= max_assessment_passes <= 13:
            raise ValueError("max_assessment_passes must be an integer from 1 to 13")
        self.max_assessment_passes = max_assessment_passes
        self.database = Path(database)
        self.max_tool_calls = max_tool_calls
        self.operation_timeout = operation_timeout
        self.tools_factory = tools_factory
        self.require_assessments = require_assessments

    def _get_graph(self):
        if self._graph is None:
            self._graph = create_workflow(self.llm_client, max_tool_calls=self.max_tool_calls,
                                          operation_timeout=self.operation_timeout, require_assessments=self.require_assessments)
        return self._graph

    async def _events(self, app_id: str, context: AgentContext):
        if self.require_assessments:
            from .coverage import continue_assessments
            async for event, data in continue_assessments(self, app_id, context):
                yield event, data
        else:
            async for event, data in self._single_pass_events(app_id, context):
                yield event, data

    async def _single_pass_events(self, app_id, context, *, tools=None, focus=None, timeout_budget=None):
        request = InvestigationRequest(app_id=app_id.removeprefix("app:"), cluster_id=context.metadata.get("cluster_id"))
        self.llm_client.ensure_ready()
        run_id = uuid4().hex
        instruction = render_prompt(PROMPTS / "application_request.md", app_id=request.app_id)
        if request.cluster_id:
            instruction += "\n" + render_prompt(PROMPTS / "cluster_context.md", cluster_id=request.cluster_id)
        if focus:
            instruction += "\n" + render_prompt(PROMPTS / "assessment_focus.md", focus_json=json.dumps(focus))
        prompt = self.system_prompt
        if self.require_assessments:
            prompt += "\n\n" + Path(__file__).with_name("assessment_prompt.md").read_text(encoding="utf-8")
        state = {
            "app_id": request.app_id, "cluster_id": request.cluster_id,
            "messages": [ToolMessage(role="system", content=prompt),
                         ToolMessage(role="user", content=instruction)],
            "tools": tools if tools is not None else self.tools_factory() if self.tools_factory else GraphTools(self.database),
            "calls": [], "steps": [], "turns": 0,
            "case": None, "reason": None, "events": [], "mixed_submit": False,
            "focus": focus or [request.app_id],
            "visible_record_sources": [],
        }
        yield "started", {"run_id": run_id, "app_id": request.app_id}
        try:
            async with asyncio.timeout(timeout_budget if timeout_budget is not None else self.timeout_seconds):
                if any(tool["name"] == "read_case_snapshot" for tool in state["tools"].definitions) and self.max_tool_calls > 1:
                    source = "snapshot_" + uuid4().hex
                    result = await asyncio.wait_for(
                        asyncio.to_thread(state["tools"].call, "read_case_snapshot", {"limit": 20}),
                        self.operation_timeout,
                    )
                    step = ToolStep(tool_call_id=source, name="read_case_snapshot", result={**result, "tool_call_id": source})
                    state["steps"].append(step)
                    yield "tool_result", {"run_id": run_id, **step.model_dump(mode="json")}
                updates = self._get_graph().astream(state, stream_mode="updates",
                                                    config={"recursion_limit": 2 * self.max_tool_calls + 4})
                async with aclosing(updates):
                    async for update in updates:
                        for values in update.values():
                            state.update(values)
                            for event in values.get("events", []):
                                yield event["event"], {"run_id": run_id, **event["data"]}
        except TimeoutError:
            state["reason"] = "operation_timeout"
        except Exception as error:
            logger.error("Investigation failed, run_id=%s", run_id)
            code = getattr(error, "code", None)
            state["reason"] = f"provider_error_{code}" if code in {400, 401, 402, 403, 404, 429, 500, 502, 503, 504} else "execution_failed"
        case = state["case"]
        if case is None or state["reason"] is not None:
            case = CaseSubmission(verdict="inconclusive", confidence=0,
                                  benign_explanation="Chưa đủ dữ liệu để loại trừ các khả năng vô hại và kết luận.")
        reason = state["reason"]
        status = "completed" if reason is None else (
            "limit_reached" if reason == "max_tool_calls_reached" else "failed"
        )
        result = InvestigationResult(run_id=run_id, app_id=request.app_id,
                                     conversation_id=context.conversation_id, status=status,
                                     reason=reason, case=case, steps=state["steps"], model_turns=state["turns"])
        yield "done", result.model_dump(mode="json")

    async def investigate(self, app_id: str, context: AgentContext | None = None) -> InvestigationResult:
        async for event, data in self._events(app_id, context or AgentContext()):
            if event == "done":
                return InvestigationResult.model_validate(data)
        raise RuntimeError("Investigation ended without a result")

    async def run(self, message: str, context: AgentContext) -> ChatResponse:
        result = await self.investigate(message, context)
        return ChatResponse(agent_id=self.agent_id, conversation_id=context.conversation_id,
                            message=result.model_dump_json())

    async def stream(self, message: str, context: AgentContext):
        async for event, data in self._events(message, context):
            yield format_sse(event, data)
