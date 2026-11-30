import os

from app.core.config import load_environment

from .deepseek_client import DEFAULT_BASE_URL, DEFAULT_MODEL, DeepSeekToolClient
from .tool_llm import UnconfiguredToolLLMClient


def configured_tool_client():
    load_environment()
    key = os.environ.get("LLM_API_KEY", "").strip()
    model = os.environ.get("LLM_MODEL_NAME", "").strip() or DEFAULT_MODEL
    if not model.lower().startswith("deepseek"):
        raise ValueError("LLM_MODEL_NAME must be a DeepSeek model")
    if not key:
        return UnconfiguredToolLLMClient()
    return DeepSeekToolClient(
        api_key=key, model=model,
        base_url=os.environ.get("LLM_BASE_URL", "").strip() or DEFAULT_BASE_URL,
    )
