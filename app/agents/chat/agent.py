import asyncio
import json
from pathlib import Path

from pydantic import ValidationError

from app.agents.base import BaseAgent
from app.services.tool_llm import ToolMessage
from app.core.clock import vntime_now

from .schemas import ChatAnswer
from .planning import prepare_evidence


class ChatAgent(BaseAgent):
    agent_id = "chat"
    name = "Trợ lý chống lừa đảo"
    prompt_file = Path(__file__).parent / "prompts" / "conversation.md"

    def __init__(self, client, *, max_tool_calls=6, timeout_seconds=90):
        super().__init__(client, timeout_seconds=timeout_seconds)
        if type(max_tool_calls) is not int or not 1 <= max_tool_calls <= 12:
            raise ValueError("max_tool_calls must be an integer from 1 to 12")
        self.max_tool_calls = max_tool_calls

    async def chat(self, message, *, history, tools):
        self.llm_client.ensure_ready()
        messages = [
            ToolMessage(
                role="system",
                content=self.system_prompt.replace(
                    "{current_date}", vntime_now().date().isoformat()
                ),
            )
        ]
        messages.extend(ToolMessage(role=role, content=content) for role, content in history)
        messages.append(ToolMessage(role="user", content=message))
        definitions = tools.definitions() + [
            {
                "name": "submit_answer",
                "description": "Trả lời khách hàng, chỉ dẫn nguồn đã truy xuất",
                "parameters": ChatAnswer.model_json_schema(),
            }
        ]
        async with asyncio.timeout(self.timeout_seconds):
            context, calls = await prepare_evidence(
                self.llm_client, messages, tools, max_calls=self.max_tool_calls
            )
            messages.append(context)
            if calls >= self.max_tool_calls:
                return tools.fallback(
                    "Giới hạn truy xuất chưa đủ để hoàn thành kiểm tra. Hãy thử lượt hỏi khác."
                )
            for _ in range(self.max_tool_calls + 2):
                turn = await self.llm_client.complete(messages, definitions)
                messages.append(
                    ToolMessage(
                        role="assistant",
                        content=turn.text,
                        tool_calls=turn.tool_calls,
                        provider_content=turn.provider_content,
                    )
                )
                if not turn.tool_calls:
                    break
                for call in turn.tool_calls:
                    if calls >= self.max_tool_calls:
                        return tools.fallback(
                            "Đã tới giới hạn truy xuất của lượt hỏi. Bạn có thể hỏi tiếp để kiểm tra thêm."
                        )
                    calls += 1
                    if call.name == "submit_answer":
                        try:
                            answer = ChatAnswer.model_validate(call.arguments)
                            return tools.finish(answer)
                        except ValidationError as error:
                            tools.steps.append(
                                {"tool": "submit_answer", "ok": False, "error": "invalid_schema"}
                            )
                            result = {
                                "ok": False,
                                "error": "Câu trả lời chưa đúng schema. Sửa các trường được nêu, không lặp lại cùng dữ liệu lỗi.",
                                "fields": [
                                    {"field": ".".join(map(str, item["loc"])), "code": item["type"]}
                                    for item in error.errors(include_input=False, include_url=False)
                                ],
                            }
                        except ValueError as error:
                            tools.steps.append(
                                {"tool": "submit_answer", "ok": False, "error": "ungrounded_answer"}
                            )
                            result = {"ok": False, "error": str(error)}
                    else:
                        result = await tools.call(call.name, call.arguments)
                    messages.append(
                        ToolMessage(
                            role="tool",
                            tool_call_id=call.id,
                            content=json.dumps(result, ensure_ascii=False),
                        )
                    )
        return tools.fallback(
            "Chưa tạo được câu trả lời có căn cứ. Hãy bổ sung nội dung tin nhắn hoặc hỏi cụ thể hơn."
        )

    async def run(self, message, context):
        raise ValueError("ChatAgent requires authenticated customer tools and server-owned history")
