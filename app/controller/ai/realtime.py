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
    """Tổng quan hàng việc AI: số việc theo trạng thái + tuổi việc chờ lâu nhất (giây)."""
    runtime(request)
    tools = request.app.state.backend_tools
    counts = {r["status"]: r["n"] for r in tools.q("SELECT status, COUNT(*) AS n FROM ai_events GROUP BY status")}
    oldest = tools.q("SELECT EXTRACT(EPOCH FROM now()-MIN(created_at))::int AS s FROM ai_events "
                     "WHERE status IN ('pending','retry','waiting_for_model')")[0]["s"]
    return {"counts": counts, "oldest_pending_seconds": oldest}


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
