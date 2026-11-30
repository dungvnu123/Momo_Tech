"""Aggregate LLM usage metadata without retaining prompts or raw log lines."""

import json
from collections import Counter
from math import isfinite
import re

TRACE_FIELDS = ("run_id", "event_id", "conversation_id", "request_id", "alert_id", "chat_request_id")
TOKEN_FIELDS = ("input_tokens", "output_tokens", "total_tokens", "cache_hit_tokens", "cache_miss_tokens")
_LABEL = re.compile(r"[A-Za-z0-9_.:/-]{1,128}")
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_FINISH_REASONS = {"stop", "tool_calls", "length", "content_filter", "insufficient_system_resource", "aborted"}


def _label(value):
    return value if isinstance(value, str) and _LABEL.fullmatch(value) else None


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _object(line):
    # Docker Compose adds a service prefix; Docker JSON-file logs wrap the line.
    source = _ANSI.sub("", line).lstrip("\ufeff \t\r\n")
    start = source.find("{")
    if start < 0:
        return None
    value = json.loads(source[start:])
    if isinstance(value, dict) and "event" not in value and isinstance(value.get("log"), str):
        source = value["log"].strip()
        start = source.find("{")
        value = json.loads(source[start:]) if start >= 0 else None
    return value if isinstance(value, dict) else None


def _percentile(values, fraction):
    if not values:
        return None
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    return round(values[lower] + (values[upper] - values[lower]) * (position - lower), 2)


class _Totals:
    def __init__(self):
        self.attempts = self.retries = self.errors = self.unknown_retry = 0
        self.tokens = {field: [0, 0] for field in TOKEN_FIELDS}
        self.durations = []
        self.counters = {field: Counter() for field in ("status_codes", "error_codes", "features", "models", "finish_reasons")}

    def add(self, record):
        self.attempts += 1
        attempt = _count(record.get("attempt"))
        self.retries += attempt is not None and attempt > 1
        self.unknown_retry += attempt is None or attempt == 0
        status = record.get("status_code")
        status = status if type(status) is int and 100 <= status <= 599 else None
        self.counters["status_codes"][str(status) if status is not None else "unknown"] += 1
        error = record.get("error_code")
        self.errors += bool(error) or (status is not None and status >= 400)
        if error:
            self.counters["error_codes"][_label(error) or "unclassified"] += 1
        for field, output in (("feature", "features"), ("model", "models")):
            self.counters[output][_label(record.get(field)) or "unknown"] += 1
        finish = record.get("finish_reason")
        if isinstance(finish, str) and finish in _FINISH_REASONS:
            self.counters["finish_reasons"][finish] += 1
        for field in TOKEN_FIELDS:
            value = _count(record.get(field))
            if value is None:
                self.tokens[field][1] += 1
            else:
                self.tokens[field][0] += value
        duration = record.get("duration_ms")
        if type(duration) in (int, float) and isfinite(duration) and duration >= 0:
            self.durations.append(duration)

    def result(self):
        durations = sorted(self.durations)
        total_duration = round(sum(durations), 2)
        return {
            "http_attempts": self.attempts,
            "retry_http_attempts": self.retries,
            "attempts_without_retry_metadata": self.unknown_retry,
            "error_attempts": self.errors,
            "tokens": {field: {"known_sum": values[0], "unknown_attempts": values[1],
                               "total": None if values[1] else values[0]} for field, values in self.tokens.items()},
            "http_duration_ms": {"known_attempts": len(durations), "unknown_attempts": self.attempts - len(durations),
                                 "known_sum": total_duration,
                                 "mean": round(total_duration / len(durations), 2) if durations else None,
                                 "p50": _percentile(durations, .5), "p95": _percentile(durations, .95),
                                 "max": round(durations[-1], 2) if durations else None},
            **{field: dict(sorted(values.items())) for field, values in self.counters.items()},
        }


def summarize_usage(lines, *, group_by="auto"):
    """Summarize each logged HTTP attempt; missing usage is never assumed zero.

    Auto grouping prefers run, event, conversation, request, then alert IDs.
    Select one field explicitly to combine all records for that identifier.
    """
    if group_by not in ("auto", *TRACE_FIELDS):
        raise ValueError("Unknown usage grouping")
    summary, groups = _Totals(), {}
    scanned = malformed = ignored = unattributed = 0
    for line in lines:
        scanned += 1
        try:
            record = _object(line)
        except (ValueError, RecursionError):
            malformed += 1
            continue
        if not record or record.get("event") != "llm_usage":
            ignored += 1
            continue
        fields = TRACE_FIELDS if group_by == "auto" else (group_by,)
        key = next(((field, value) for field in fields if (value := _label(record.get(field)))), None)
        if key is None:
            unattributed += 1
        summary.add(record)
        if key not in groups:
            groups[key] = _Totals()
        groups[key].add(record)
    return {
        "scope": "Logged LLM HTTP attempts only; duplicate log lines are counted again. Unknown usage is not zero. HTTP durations include errors and retries, not end-to-end case latency.",
        "group_by": group_by,
        "lines_read": scanned, "ignored_lines": ignored, "malformed_lines": malformed,
        "unattributed_attempts": unattributed,
        "summary": summary.result(),
        "by_trace": [{"trace": {key[0]: key[1]} if key else {}, **groups[key].result()}
                     for key in sorted(groups, key=lambda item: item or ("", ""))],
    }
