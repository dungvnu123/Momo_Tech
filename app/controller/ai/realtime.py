from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/realtime", tags=["realtime"])


def runtime(request):
    service = getattr(request.app.state, "realtime_service", None)
    if service is None:
        raise HTTPException(503, "Realtime backend is unavailable")
    return service


@router.get("/events")
def events(request: Request, limit: int = 20, before: int = 0, status: str = ""):
    """Mới nhất trước. Trang sau: before = sequence của dòng cuối trang trước (ổn định khi có việc mới chen vào)."""
    runtime(request)
    statuses = [s for s in status.split(",") if s]
    return request.app.state.backend_tools.q(
        "SELECT sequence,event_id,kind,source_id,app_id,occurred_at,status,attempts,error_code,result,"
        "created_at::text AS created_at,available_at::text AS available_at "
        "FROM ai_events WHERE (?=0 OR sequence<?) AND (cardinality(?::text[])=0 OR status=ANY(?::text[])) "
        "ORDER BY sequence DESC LIMIT ?",
        before, before, statuses, statuses, max(1, min(limit, 100)),
    )


@router.get("/summary")
def summary(request: Request):
    """Thống kê cùng một snapshot; quan sát lease hết hạn, không thu hồi hay chạy việc."""
    runtime(request)
    tools = request.app.state.backend_tools
    rows = tools.q(
        "SELECT status,error_code,COUNT(*) AS n,"
        "COUNT(*) FILTER (WHERE status='running' AND lease_until<now()) AS expired_leases,"
        "EXTRACT(EPOCH FROM now()-MIN(created_at))::int AS oldest_seconds "
        "FROM ai_events GROUP BY status,error_code"
    )
    counts, errors = {}, {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + row["n"]
        if row["error_code"]:
            errors[row["error_code"]] = errors.get(row["error_code"], 0) + row["n"]
    oldest = max((row["oldest_seconds"] for row in rows
                  if row["status"] in {"pending", "retry", "waiting_for_model"}), default=None)
    return {
        "counts": counts, "oldest_pending_seconds": oldest,
        "running_count": counts.get("running", 0),
        "expired_lease_count": sum(row["expired_leases"] for row in rows),
        "retrying_count": counts.get("retry", 0),
        "failed_count": counts.get("failed", 0),
        "error_counts": errors,
    }


@router.post("/process")
async def process(request: Request):
    from app.backend.staff.sessions import actor
    actor(request, request.app.state.backend_tools, "investigator")
    return {"processed": await runtime(request).process_one()}


@router.post("/events/{event_id}/retry")
def retry(event_id: str, request: Request):
    from app.backend.staff.sessions import actor
    actor(request, request.app.state.backend_tools, "investigator")
    runtime(request)
    rows = request.app.state.backend_tools.q(
        "UPDATE ai_events SET status='retry',attempts=0,available_at=now(),error_code=NULL "
        "WHERE event_id=? AND status IN ('failed','waiting_for_model') RETURNING event_id",
        event_id,
    )
    if not rows:
        raise HTTPException(409, "Only failed or waiting events can be retried")
    return {"queued": True}
