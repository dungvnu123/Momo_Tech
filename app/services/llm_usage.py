"""Safe usage metadata; prompts, tool arguments and credentials never enter logs."""

import json
import logging
import re
from contextlib import contextmanager
from contextvars import ContextVar

_feature = ContextVar("llm_feature", default=None)
logger = logging.getLogger("app.llm.usage")
if not any(getattr(handler, "thienla_llm_usage", False) for handler in logger.handlers):
    handler = logging.StreamHandler()
    handler.thienla_llm_usage = True
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


@contextmanager
def llm_feature(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", name):
        raise ValueError("Use a short server-defined LLM feature name")
    token = _feature.set(name)
    try:
        yield
    finally:
        _feature.reset(token)


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _feature_name(payload):
    if _feature.get():
        return _feature.get()
    names = set()
    for tool in payload.get("tools", []):
        if not isinstance(tool, dict):
            continue
        function = tool.get("function")
        name = function.get("name") if isinstance(function, dict) else None
        name = name or tool.get("type")
        if isinstance(name, str):
            names.add(name)
    for name, feature in (
        ("submit_case", "investigation"), ("submit_answer", "chat_answer"),
        ("plan_chat", "chat_plan"), ("deepseek_web_search", "public_web_search"),
    ):
        if name in names:
            return feature
    if len(names) == 1:
        name = next(iter(names))
        if re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", name):
            return name
    if any(
        isinstance(message.get("content"), list)
        and any(part.get("type") == "image_url" for part in message["content"] if isinstance(part, dict))
        for message in payload.get("messages", []) if isinstance(message, dict)
    ):
        return "image_transcription"
    return "text" if not names else "tool_workflow"


def record_usage(payload, response, *, status_code, attempt, duration_ms, observer=None, error_code=None):
    response = response if isinstance(response, dict) else {}
    usage = response.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("prompt_tokens_details")
    details = details if isinstance(details, dict) else {}
    input_tokens = _count(usage.get("prompt_tokens"))
    cache_hit = _count(usage.get("prompt_cache_hit_tokens"))
    if cache_hit is None:
        cache_hit = _count(details.get("cached_tokens"))
    cache_miss = _count(usage.get("prompt_cache_miss_tokens"))
    if cache_miss is None and input_tokens is not None and cache_hit is not None and cache_hit <= input_tokens:
        cache_miss = input_tokens - cache_hit
    choices = response.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    identifier = response.get("id")
    identifier = identifier if isinstance(identifier, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", identifier) else None
    finish_reason = choice.get("finish_reason")
    finish_reason = finish_reason if isinstance(finish_reason, str) and finish_reason in {
        "stop", "tool_calls", "length", "content_filter", "insufficient_system_resource", "aborted",
    } else None
    record = {
        "event": "llm_usage", "feature": _feature_name(payload), "model": payload.get("model"),
        "response_id": identifier,
        "input_tokens": input_tokens, "cache_hit_tokens": cache_hit, "cache_miss_tokens": cache_miss,
        "output_tokens": _count(usage.get("completion_tokens")), "total_tokens": _count(usage.get("total_tokens")),
        "finish_reason": finish_reason, "status_code": status_code,
        "attempt": attempt, "duration_ms": round(duration_ms, 2),
    }
    if error_code is not None:
        record["error_code"] = error_code
    logger.info(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
    if observer is not None:
        try:
            observer(dict(record))
        except Exception:
            logger.warning('{"event":"llm_usage_observer_failed"}')
    return record
