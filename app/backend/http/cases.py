import json
from uuid import uuid4

from fastapi import Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.security import vntime_now
from ..cases import workflow as wf
from ..knowledge import indicators as kb
from ..staff.sessions import actor
from .shield import analyze_with_fallback


class WorkflowIn(BaseModel):
    expected_version: int = Field(ge=0)
    status: str | None = None
    assignee: str | None = Field(default=None, max_length=64)   # "" = bỏ phân công
    reason: str = Field(default="", max_length=500)


class IndicatorReviewIn(BaseModel):
    status: str
    reason: str = Field(min_length=1, max_length=1000)
    expected_version: int = Field(ge=0)


class ReportIn(BaseModel):
    text: str = Field(min_length=5, max_length=2000)
    app_id: str | None = Field(default=None, max_length=20)   # gắn hồ sơ → kích hoạt AI điều tra; không gắn → chỉ lưu nguồn


def register(app, tools, adapter, META):
    def staff(request, role):
        return actor(request, tools, role)

    def alert_or_404(aid):
        if not tools.q("SELECT 1 FROM alerts WHERE alert_id=?", aid):
            raise HTTPException(404, "Không thấy cảnh báo")

    @app.get("/api/cases/{aid}/workflow")
    def get_workflow(aid: str):
        alert_or_404(aid)
        return wf.workflow(tools, aid)

    @app.patch("/api/cases/{aid}/workflow")
    def patch_workflow(aid: str, body: WorkflowIn, request: Request):
        who = staff(request, "investigator")
        alert_or_404(aid)
        if body.assignee and not tools.q("SELECT 1 FROM staff_users WHERE username=? AND active AND role<>'viewer'", body.assignee):
            raise HTTPException(422, "Chỉ phân công được cho người duyệt / quản trị đang hoạt động")
        return wf.update_workflow(tools, who, aid, body.expected_version, body.status, body.assignee, body.reason)

    @app.get("/api/assignees")
    def assignees():
        return tools.q("SELECT username, display_name, role FROM staff_users WHERE active AND role<>'viewer' "
                       "ORDER BY role, username")

    @app.get("/api/audit")
    def audit_log(request: Request, object: str = "", limit: int = 50):
        staff(request, "admin")
        return tools.q("SELECT actor, role, action, object, detail, at::text AS at FROM audit_events "
                       "WHERE (?='' OR object=?) ORDER BY id DESC LIMIT ?", object, object, max(1, min(limit, 200)))

    @app.get("/api/knowledge/indicators")
    def indicators(q: str = "", status: str = "", cursor: str = "", limit: int = 50):
        return kb.search(tools, q.strip(), status, cursor, max(1, min(limit, 200)))

    @app.get("/api/knowledge/indicators/{indicator:path}/detail")
    def indicator_detail(indicator: str):
        return kb.detail(tools, indicator)

    @app.post("/api/knowledge/indicators/{indicator:path}/reviews")
    def indicator_review(indicator: str, body: IndicatorReviewIn, request: Request):
        return kb.review(tools, staff(request, "reviewer"), indicator, body.status, body.reason, body.expected_version)

    @app.post("/api/reports")
    async def submit_report(body: ReportIn, request: Request,
                            idempotency_key: str | None = Header(default=None, max_length=100)):
        """GỬI báo tin (lưu nguồn + phát việc cho AI). Khác /api/shield/analyze = chỉ phân tích thử, không lưu."""
        who = staff(request, "investigator")
        from app.backend.wallet import persistence as writes
        from app.backend.events import publish
        if body.app_id and not tools.apps([body.app_id]):
            raise HTTPException(422, "Không thấy hồ sơ")
        sender = {"phone": "staff:" + who["user_id"]}   # khoá chống gửi lặp theo user_id người gửi
        payload = body.model_dump()
        if idempotency_key:
            old = writes.stored(tools, sender, "report", idempotency_key, writes.request_hash(payload))
            if old:
                return old
        analysis = await analyze_with_fallback(adapter, body.text)
        ts = vntime_now().isoformat(timespec="seconds")
        with tools.transaction():
            old = writes.replay(tools, sender, "report", idempotency_key, payload)
            if old:
                return old
            rid = "TBN" + uuid4().hex
            tools.run("INSERT INTO reports VALUES (?,?,?,?,?,?)", rid, ts, "", f"Nhân viên ({who['user']})", body.text,
                      json.dumps(analysis, ensure_ascii=False))
            event = publish(tools, "report", rid, body.app_id, ts) if body.app_id else None
            wf.audit(tools, who, "report.submit", rid, app_id=body.app_id, verdict=analysis.get("verdict"))
            out = {"report_id": rid, "verdict": analysis.get("verdict"), "mode": analysis.get("mode"), "event_id": event,
                   "confidence": analysis.get("confidence"),
                   "unresolved_receivers": analysis.get("unresolved_receivers", []),
                   "note": None if event else "Chưa gắn hồ sơ — đã lưu nguồn tin, chưa kích hoạt AI điều tra."}
            if "assessment_status" in analysis:
                out["assessment_status"] = analysis["assessment_status"]
            return writes.remember(tools, sender, "report", idempotency_key, out)
