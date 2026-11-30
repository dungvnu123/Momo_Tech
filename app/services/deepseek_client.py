import asyncio
import json

import httpx

from .deepseek_chat import DeepSeekChatCapabilities
from .llm_client import LLMNotConfiguredError
from .tool_llm import ModelTurn, ToolCall, ToolMessage


DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"


def to_deepseek_messages(messages: list[ToolMessage]) -> list[dict]:
    result, call_ids = [], set()
    for message in messages:
        item = {"role": message.role, "content": message.content}
        if message.role == "assistant":
            if message.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments, ensure_ascii=False),
                        },
                    }
                    for call in message.tool_calls
                ]
                call_ids.update(call.id for call in message.tool_calls)
            if message.provider_content is not None:
                reasoning = message.provider_content.get("reasoning_content")
                if isinstance(reasoning, str):
                    item["reasoning_content"] = reasoning
        elif message.role == "tool":
            if message.tool_call_id not in call_ids:
                raise ValueError("Tool result does not match a model call")
            item["tool_call_id"] = message.tool_call_id
        result.append(item)
    return result


class DeepSeekAPIError(httpx.HTTPStatusError):
    @property
    def code(self):
        return self.response.status_code


class DeepSeekToolClient(DeepSeekChatCapabilities):
    provider = "deepseek"

    def __init__(
        self, *, api_key: str, model: str, timeout: float = 30.0,
        base_url: str = DEFAULT_BASE_URL,
    ):
        self._api_key = api_key
        self.model = model
        self.timeout = timeout
        self.base_url = base_url.rstrip("/")

    def ensure_ready(self):
        if not self._api_key.strip() or not self.model.strip():
            raise LLMNotConfiguredError("Set LLM_API_KEY and LLM_MODEL_NAME for DeepSeek")

    async def complete(self, messages: list[ToolMessage], tools: list[dict]) -> ModelTurn:
        self.ensure_ready()
        payload = {
            "model": self.model,
            "messages": to_deepseek_messages(messages),
            # kết luận cả cụm (đánh giá từng hồ sơ + bằng chứng) vượt 4096 token → bị cắt (finish_reason=length) → phiên lỗi
            "max_tokens": 8192,
            "thinking": {"type": "disabled"},
        }
        if tools:
            payload["tools"] = [{"type": "function", "function": tool} for tool in tools]
            payload["tool_choice"] = "required"
        response = await self._request(payload)
        choices = response.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ValueError("DeepSeek returned no choices")
        choice = choices[0]
        if choice.get("finish_reason") not in {"stop", "tool_calls"}:
            raise ValueError("DeepSeek response is incomplete or blocked")
        message = choice.get("message")
        if not isinstance(message, dict):
            raise ValueError("DeepSeek returned no message")
        text = message.get("content") or ""
        if not isinstance(text, str):
            raise ValueError("DeepSeek returned invalid text")
        calls = []
        for call in message.get("tool_calls") or []:
            try:
                function = call["function"]
                arguments = json.loads(function["arguments"])
                if not isinstance(arguments, dict):
                    raise ValueError("DeepSeek tool arguments must be an object")
                calls.append(ToolCall(id=call["id"], name=function["name"], arguments=arguments))
            except (KeyError, TypeError) as error:
                raise ValueError("DeepSeek returned an invalid tool call") from error
        if not calls and not text.strip():
            raise ValueError("DeepSeek returned an empty response")
        reasoning = message.get("reasoning_content")
        return ModelTurn(
            text=text,
            tool_calls=calls,
            provider_content={"reasoning_content": reasoning} if isinstance(reasoning, str) else None,
        )

    async def _request(self, payload):
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for attempt in range(3):
                try:
                    response = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self._api_key}"},
                        json=payload,
                    )
                except httpx.TimeoutException as error:
                    raise TimeoutError("DeepSeek request timed out") from error
                if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                    await asyncio.sleep(2 ** attempt)
                    continue
                if response.is_error:
                    raise DeepSeekAPIError(
                        f"DeepSeek request failed (HTTP {response.status_code})",
                        request=response.request, response=response,
                    )
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError("DeepSeek returned an invalid response")
                return data

    async def ainvoke(self, messages):
        response = await self.complete([ToolMessage(**message) for message in messages], [])
        return response.text

    async def astream(self, messages):
        yield await self.ainvoke(messages)
