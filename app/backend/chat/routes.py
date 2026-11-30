from pathlib import Path
from app.utils import load_prompt_catalog

import asyncio
import hashlib
import json
import os
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.agents.chat import ChatAgent
from app.services.json_payload import compact_json
from app.services.llm_client import LLMNotConfiguredError
from app.services.llm_usage import async_llm_trace
from app.backend.wallet.runtime import me

from .media import decode_image
from .repository import ChatRepository
from .tools import ChatTools

_TEXT = load_prompt_catalog(Path(__file__).parent / 'prompts/context.json')


class MessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    message: str = Field(default="", max_length=4000)
    image: str | None = Field(default=None, max_length=2_800_000)

    @field_validator("image")
    @classmethod
    def image_content(cls, value):
        if value is not None:
            decode_image(value)
        return value

    @model_validator(mode="after")
    def nonempty(self):
        if not self.message.strip() and self.image is None:
            raise ValueError("Hãy nhập tin nhắn hoặc chọn ảnh")
        return self


def register(router, wallet, application):
    repository = ChatRepository(wallet.tools)
    agent = ChatAgent(application.state.tool_llm_client)
    application.state.chat_agent = agent

    @router.get("/chat/conversations")
    def conversations(request: Request):
        return {"items": repository.list(me(wallet, request)["phone"])}

    @router.post("/chat/conversations")
    def create(request: Request):
        return repository.create(me(wallet, request)["phone"])

    @router.get("/chat/conversations/{conversation_id}")
    def conversation(conversation_id: str, request: Request):
        phone = me(wallet, request)["phone"]
        return {
            **repository.owned(phone, conversation_id),
            "turns": repository.turns(phone, conversation_id),
            "history_limit": 20,
        }

    @router.post("/chat/conversations/{conversation_id}/messages")
    async def message(conversation_id: str, body: MessageIn, request: Request):
        phone = me(wallet, request)["phone"]
        identifier = str(body.request_id)
        digest = hashlib.sha256(
            json.dumps(body.model_dump(mode="json"), sort_keys=True).encode()
        ).hexdigest()
        cached, attempt = repository.reserve(
            phone, conversation_id, identifier, digest, body.message.strip() or "[Ảnh tin nhắn]"
        )
        if cached is not None:
            return cached
        image_text = ""
        try:
            async with asyncio.timeout(125), async_llm_trace(conversation_id=conversation_id, chat_request_id=identifier):
                client = application.state.tool_llm_client
                client.ensure_ready()
                if body.image:
                    if not callable(getattr(client, "read_message_image", None)):
                        raise LLMNotConfiguredError("Image reading is unavailable")
                    mime, data = decode_image(body.image)
                    image_text = await asyncio.wait_for(client.read_message_image(mime, data), 30)
                    if not isinstance(image_text, str) or not image_text.strip():
                        raise ValueError("Empty image text")
                    image_text = image_text[:4000]
                turns = [
                    turn
                    for turn in repository.turns(phone, conversation_id)
                    if turn["status"] == "completed"
                ][-6:]
                history, sources, inputs = [], [], []
                for turn in turns:
                    content = turn["message"] + (
                        _TEXT['image_heading'] + turn["image_text"]
                        if turn["image_text"]
                        else ""
                    )
                    previous = {
                        key: turn["response"].get(key)
                        for key in ("message", "status", "follow_up", "sources", "limitations")
                    }
                    history.extend(
                        [
                            ("user", content[:6000]),
                            ("assistant", compact_json(previous)),
                        ]
                    )
                    inputs.append(content)
                    sources.extend(turn["response"].get("sources", []))
                content = body.message + (
                    _TEXT['image_heading'] + image_text if image_text else ""
                )
                tools = ChatTools(
                    wallet.tools,
                    application.state.ai_service,
                    client,
                    user_messages=[*inputs, content],
                    sources=sources[-24:],
                    has_image=bool(image_text),
                    web_enabled=os.environ.get("CHAT_WEB_SEARCH_ENABLED", "1") == "1",
                )
                if image_text:
                    tools.source(
                        "image", "Nội dung đọc từ ảnh bạn gửi", verification_status="unverified"
                    )
                response = await agent.chat(content, history=history, tools=tools)
                response.update(
                    conversation_id=conversation_id, request_id=identifier, image_text=image_text
                )
                if not repository.finish(
                    conversation_id, identifier, response, image_text, attempt
                ):
                    raise HTTPException(
                        409, "Lượt xử lý đã hết hiệu lực; hãy tải lại kết quả hội thoại"
                    )
                return response
        except HTTPException:
            raise
        except LLMNotConfiguredError:
            repository.fail(conversation_id, identifier, "not_configured", attempt)
            raise HTTPException(
                503,
                "Chatbot hoặc chức năng đọc ảnh chưa được cấu hình; bạn có thể gửi nội dung dạng chữ",
            ) from None
        except TimeoutError:
            repository.fail(conversation_id, identifier, "timeout", attempt)
            raise HTTPException(504, "Chatbot phản hồi quá lâu; hãy thử gửi lại") from None
        except asyncio.CancelledError:
            repository.fail(conversation_id, identifier, "cancelled", attempt)
            raise
        except Exception:
            repository.fail(conversation_id, identifier, "provider_error", attempt)
            raise HTTPException(
                502, "Chưa tạo được câu trả lời; bạn có thể gửi lại tin nhắn này"
            ) from None
