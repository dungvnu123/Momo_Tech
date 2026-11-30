import base64

from app.agents.chat.prompts import load_chat_prompt
from app.backend.chat.web import safe_source_url
from app.core.clock import vntime_now

from .llm_client import LLMNotConfiguredError


FLASH_MODELS = frozenset({
    "deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp",
})


def _chat_message(response):
    choices = response.get("choices") if isinstance(response, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("DeepSeek returned no choices")
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        raise ValueError("DeepSeek response is incomplete or blocked")
    message = choice.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        raise ValueError("DeepSeek returned invalid text")
    if message.get("refusal"):
        raise ValueError("DeepSeek refused the request")
    return message


class DeepSeekChatCapabilities:
    def _ensure_chat_capability(self):
        self.ensure_ready()
        if self.model not in FLASH_MODELS:
            raise LLMNotConfiguredError("DeepSeek web search and image reading require a Flash model")

    async def read_message_image(self, mime_type, data):
        self._ensure_chat_capability()
        if mime_type not in {"image/png", "image/jpeg", "image/webp"} or not isinstance(data, bytes) or not data:
            raise ValueError("A PNG, JPEG or WebP image is required")
        response = await self._request({
            "model": self.model,
            "messages": [
                {"role": "system", "content": load_chat_prompt("image_transcription")},
                {"role": "user", "content": [{
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{base64.b64encode(data).decode('ascii')}"},
                }]},
            ],
            "thinking": {"type": "disabled"},
            "max_tokens": 2500,
            "temperature": 0,
        })
        text = _chat_message(response)["content"]
        if not text.strip():
            raise ValueError("DeepSeek returned an empty image transcription")
        return text[:4000]

    async def search_public_web(self, query):
        self._ensure_chat_capability()
        response = await self._request({
            "model": self.model,
            "messages": [
                {"role": "system", "content": load_chat_prompt(
                    "web_verification", current_date=vntime_now().date().isoformat(),
                )},
                {"role": "user", "content": query},
            ],
            "thinking": {"type": "disabled"},
            "tools": [{"type": "deepseek_web_search"}],
            "max_tokens": 3000,
            "temperature": 0,
        })
        message = _chat_message(response)
        content, sources, spans = message["content"], {}, set()
        annotations = message.get("annotations")
        for annotation in annotations if isinstance(annotations, list) else []:
            if not isinstance(annotation, dict) or annotation.get("type") != "url_citation":
                continue
            citation = annotation.get("url_citation")
            if not isinstance(citation, dict):
                continue
            start, end = citation.get("start_index"), citation.get("end_index")
            url = citation.get("url")
            if (
                type(start) is not int or type(end) is not int
                or not 0 <= start < end <= len(content)
                or not content[start:end].strip()
                or not isinstance(url, str) or not safe_source_url(url)
            ):
                continue
            title = citation.get("title")
            sources.setdefault(url, {"title": title if isinstance(title, str) and title.strip() else url, "url": url})
            spans.add((start, end))
        return {
            "sources": list(sources.values()),
            "summary": "\n".join(content[start:end].strip() for start, end in sorted(spans)),
        }
