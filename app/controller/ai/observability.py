"""Read-only, staff-scoped views of bounded, safe LLM attempt metadata."""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from math import isfinite
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.backend.staff.sessions import current_user
from app.observability import summarize_usage
from app.observability.usage import TRACE_FIELDS, TOKEN_FIELDS

router = APIRouter(prefix="/observability", tags=["observability"])
Grouping = Literal["auto", "run_id", "event_id", "chat_request_id", "conversation_id", "request_id", "alert_id"]
LABEL = re.compile(r"[A-Za-z0-9_.:/-]{1,128}")
FINISH_REASONS = {"stop", "tool_calls", "length", "content_filter", "insufficient_system_resource", "aborted"}
STORAGE_COUNTS = ("retained_records", "max_records", "dropped_records", "history_loaded_records",
                  "queue_size", "queued_records", "queue_capacity", "queue_dropped_records", "io_errors",
                  "load_errors", "rejected_records", "evicted_records", "written_records", "max_bytes", "backup_count")
STORAGE_FLAGS = ("persistence_enabled", "persistence_available", "persistence_degraded", "path_configured",
                 "started", "closed", "shutdown_incomplete")


def _label(value):
    return value if isinstance(value, str) and LABEL.fullmatch(value) else None


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return instant.replace(tzinfo=timezone.utc) if instant.tzinfo is None else instant.astimezone(timezone.utc)
    except ValueError:
        return None


def _authorize(request):
    policy = getattr(request.app.state, "web_security", None)
    if policy is None:
        raise HTTPException(503, "Chưa có cấu hình truy cập")
    if not policy.password:
        return
    store = getattr(request.app.state, "backend_tools", None)
    if store is None:
        raise HTTPException(401, "Cần đăng nhập bằng tài khoản nhân viên")
    user = current_user(request, store)
    if user.get("role") not in {"viewer", "investigator", "reviewer", "admin"}:
        raise HTTPException(403, "Tài khoản này không được xem usage AI")


def _safe_record(record):
    identifier = _label(record.get("record_id"))
    instant = _instant(record.get("timestamp"))
    if identifier is None or instant is None:
        return None
    safe = {"event": "llm_usage", "record_id": identifier,
            "timestamp": instant.isoformat(timespec="milliseconds"),
            "feature": _label(record.get("feature")) or "unknown",
            "model": _label(record.get("model")) or "unknown"}
    for field in TRACE_FIELDS:
        if value := _label(record.get(field)):
            safe[field] = value
    for field in (*TOKEN_FIELDS, "attempt"):
        value = record.get(field)
        safe[field] = value if type(value) is int and value >= 0 else None
    status = record.get("status_code")
    safe["status_code"] = status if type(status) is int and 100 <= status <= 599 else None
    duration = record.get("duration_ms")
    safe["duration_ms"] = round(duration, 2) if type(duration) in (int, float) and isfinite(duration) and duration >= 0 else None
    safe["response_id"] = _label(record.get("response_id"))
    safe["error_code"] = (_label(record["error_code"]) or "unclassified") if record.get("error_code") else None
    finish = record.get("finish_reason")
    safe["finish_reason"] = finish if isinstance(finish, str) and finish in FINISH_REASONS else None
    return safe


def _storage(snapshot):
    source = snapshot.get("storage", {})
    result = {key: value for key in STORAGE_COUNTS
              if type(value := source.get(key)) is int and value >= 0}
    result.update({key: value for key in STORAGE_FLAGS if type(value := source.get(key)) is bool})
    return result


def _cursor(request, value=None, *, payload=None):
    secret = request.app.state.web_security.secret
    if payload is not None:
        encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
        return encoded + "." + hmac.new(secret, encoded.encode(), hashlib.sha256).hexdigest()
    try:
        encoded, signature = value.rsplit(".", 1)
        expected = hmac.new(secret, encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        decoded = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        if not isinstance(decoded, dict) or decoded.get("v") != 1:
            raise ValueError
        return decoded
    except (ValueError, TypeError, UnicodeError):
        raise HTTPException(422, "Cursor không hợp lệ; tải lại từ đầu") from None


def _read(request, *, endpoint, hours, feature, group_by, trace_id, cursor, until):
    _authorize(request)
    if any(value is not None and _label(value) is None for value in (feature, trace_id)):
        raise HTTPException(422, "Bộ lọc usage không hợp lệ")
    store = getattr(request.app.state, "ai_usage_store", None)
    if store is None:
        raise HTTPException(503, "Chưa có bộ ghi usage AI")
    filters = {"feature": feature, "group_by": group_by, "trace_id": trace_id}
    selector = {"endpoint": endpoint, "hours": hours, **filters}
    page = _cursor(request, cursor) if cursor else None
    if page and any(page.get(key) != value for key, value in selector.items()):
        raise HTTPException(422, "Cursor không khớp bộ lọc; tải lại từ đầu")
    now = datetime.now(timezone.utc)
    until = (until.replace(tzinfo=timezone.utc) if until.tzinfo is None else until.astimezone(timezone.utc)) if until else now
    end = _instant(page.get("until")) if page else min(until, now)
    if end is None:
        raise HTTPException(422, "Cursor không hợp lệ; tải lại từ đầu")
    snapshot = store.snapshot()
    records = [safe for record in snapshot["records"] if isinstance(record, dict) and (safe := _safe_record(record))]
    if page and page.get("first_record_id") is not None and not any(
        record["record_id"] == page["first_record_id"] for record in records
    ):
        raise HTTPException(422, "Trang usage đã hết hiệu lực; tải lại từ đầu")
    anchor = page.get("anchor_record_id") if page else (records[-1]["record_id"] if records else None)
    if anchor is not None:
        anchor_index = next((index for index, record in enumerate(records) if record["record_id"] == anchor), None)
        if anchor_index is None:
            raise HTTPException(422, "Trang usage đã hết hiệu lực; tải lại từ đầu")
        records = records[:anchor_index + 1]
    start = end - timedelta(hours=hours)
    records = [record for record in records if start <= _instant(record["timestamp"]) <= end
               and (feature is None or record["feature"] == feature)
               and (trace_id is None or any(record.get(field) == trace_id for field in TRACE_FIELDS))]
    totals = summarize_usage((json.dumps(record, separators=(",", ":")) for record in records), group_by=group_by)
    window = {"hours": hours, "from": start.isoformat(), "until": end.isoformat(), "anchor_record_id": anchor}
    base = {"window": window, "filters": filters, "storage": _storage(snapshot), "scope": totals["scope"],
            "summary": totals["summary"], "unattributed_attempts": totals["unattributed_attempts"]}
    cursor_base = {"v": 1, **selector, "until": end.isoformat(), "anchor_record_id": anchor,
                   "first_record_id": records[0]["record_id"] if records else None}
    return records, totals, base, cursor_base, page.get("after") if page else None


def _trace_key(record, group_by):
    fields = TRACE_FIELDS if group_by == "auto" else (group_by,)
    return next(((field, record[field]) for field in fields if record.get(field)), None)


def _page(request, items, *, limit, after, cursor_base, sort_key):
    items.sort(key=sort_key, reverse=True)
    if after is not None:
        if not isinstance(after, list) or len(after) != 2 or not all(isinstance(value, str) for value in after):
            raise HTTPException(422, "Cursor không hợp lệ; tải lại từ đầu")
        items = [item for item in items if sort_key(item) < tuple(after)]
    selected = items[:limit]
    next_cursor = _cursor(request, payload={**cursor_base, "after": list(sort_key(selected[-1]))}) if len(items) > limit else None
    return selected, next_cursor


@router.get("/usage")
def usage(request: Request, response: Response, hours: int = Query(default=24, ge=1, le=168),
          feature: str | None = Query(default=None, max_length=128), group_by: Grouping = "auto",
          trace_id: str | None = Query(default=None, max_length=128), limit: int = Query(default=20, ge=1, le=50),
          cursor: str | None = Query(default=None, max_length=2048), until: datetime | None = None):
    records, totals, base, cursor_base, after = _read(
        request, endpoint="usage", hours=hours, feature=feature, group_by=group_by,
        trace_id=trace_id, cursor=cursor, until=until,
    )
    metadata = {}
    for record in records:
        group = metadata.setdefault(_trace_key(record, group_by), {"last_timestamp": record["timestamp"], "trace_ids": {}})
        group["last_timestamp"] = max(group["last_timestamp"], record["timestamp"])
        for field in TRACE_FIELDS:
            if field in record:
                group["trace_ids"].setdefault(field, set()).add(record[field])
    groups = []
    for group in totals["by_trace"]:
        key = next(iter(group["trace"].items()), None)
        detail = metadata[key]
        groups.append({**group, "last_timestamp": detail["last_timestamp"],
                       "trace_ids": {field: sorted(values) for field, values in detail["trace_ids"].items()}})
    selected, next_cursor = _page(
        request, groups, limit=limit, after=after, cursor_base=cursor_base,
        sort_key=lambda group: (group["last_timestamp"], json.dumps(group["trace"], sort_keys=True, separators=(",", ":"))),
    )
    response.headers["Cache-Control"] = "no-store"
    return {**base, "by_trace": selected, "group_count": len(groups), "next_cursor": next_cursor}


@router.get("/calls")
def calls(request: Request, response: Response, hours: int = Query(default=24, ge=1, le=168),
          feature: str | None = Query(default=None, max_length=128), group_by: Grouping = "auto",
          trace_id: str | None = Query(default=None, max_length=128), limit: int = Query(default=20, ge=1, le=50),
          cursor: str | None = Query(default=None, max_length=2048), until: datetime | None = None):
    records, _, base, cursor_base, after = _read(
        request, endpoint="calls", hours=hours, feature=feature, group_by=group_by,
        trace_id=trace_id, cursor=cursor, until=until,
    )
    selected, next_cursor = _page(
        request, list(records), limit=limit, after=after, cursor_base=cursor_base,
        sort_key=lambda record: (record["timestamp"], record["record_id"]),
    )
    response.headers["Cache-Control"] = "no-store"
    return {**base, "items": selected, "total_records": len(records), "next_cursor": next_cursor}
