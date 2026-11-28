"""API xử lý vụ việc (BE-05), kho chỉ báo + gửi báo tin (BE-06). Quyền kiểm tra ở backend theo vai trò."""

import json
from uuid import uuid4

from fastapi import Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.security import vntime_now
from ..cases import workflow as wf
from ..knowledge import indicators as kb


class WorkflowIn(BaseModel):
    expected_version: int = Field(ge=0)
    status: str | None = None
    assignee: str | None = Field(default=None, max_length=40)   # "" = bỏ phân công
    reason: str = Field(default="", max_length=500)


class ReviewIn(BaseModel):
    decision: str
    reason: str = Field(min_length=1, max_length=2000)
    run_id: str | None = Field(default=None, max_length=64)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)


class IndicatorReviewIn(BaseModel):
    status: str
    reason: str = Field(min_length=1, max_length=1000)
    expected_version: int = Field(ge=0)


class ReportIn(BaseModel):
    text: str = Field(min_length=5, max_length=2000)
    app_id: str | None = Field(default=None, max_length=20)   # gắn hồ sơ → kích hoạt AI điều tra; không gắn → chỉ lưu nguồn


def register(app, tools, adapter, META):
    policy = app.state.web_security

    def alert_or_404(aid):
        if not tools.q("SELECT 1 FROM alerts WHERE alert_id=?", aid):
            raise HTTPException(404, "Không thấy cảnh báo")

    @app.get("/api/cases/{aid}/workflow")
    def get_workflow(aid: str, request: Request):
        policy.require(request, "viewer")
        alert_or_404(aid)
        return wf.workflow(tools, aid)

    @app.patch("/api/cases/{aid}/workflow")
    def patch_workflow(aid: str, body: WorkflowIn, request: Request):
        who = policy.require(request, "investigator")
        alert_or_404(aid)
        if body.assignee and not tools.q("SELECT 1 FROM staff_users WHERE username=? AND active", body.assignee):
            raise HTTPException(422, "Không có nhân viên này")
        return wf.update_workflow(tools, who, aid, body.expected_version, body.status, body.assignee, body.reason)

    @app.get("/api/cases/{aid}/reviews")
    def get_reviews(aid: str, request: Request):
        policy.require(request, "viewer")
        alert_or_404(aid)
        return wf.reviews(tools, aid)

    @app.post("/api/cases/{aid}/reviews")
    def post_review(aid: str, body: ReviewIn, request: Request):
        who = policy.require(request, "reviewer")
        alert_or_404(aid)
        return wf.add_review(tools, who, aid, body.decision, body.reason, body.run_id, body.evidence_ids)

    @app.get("/api/staff")
    def staff(request: Request):
        policy.require(request, "viewer")
        return tools.q("SELECT username, display_name, role FROM staff_users WHERE active ORDER BY role, username")

    @app.get("/api/audit")
    def audit_log(request: Request, object: str = "", limit: int = 50):
        policy.require(request, "admin")
        return tools.q("SELECT actor, role, action, object, detail, at::text AS at FROM audit_events "
                       "WHERE (?='' OR object=?) ORDER BY id DESC LIMIT ?", object, object, max(1, min(limit, 200)))

    @app.get("/api/knowledge/indicators")
    def indicators(request: Request, q: str = "", status: str = "", cursor: str = "", limit: int = 50):
        policy.require(request, "viewer")
        return kb.search(tools, q.strip(), status, cursor, max(1, min(limit, 200)))

    @app.get("/api/knowledge/indicators/{indicator:path}/detail")
    def indicator_detail(indicator: str, request: Request):
        policy.require(request, "viewer")
        return kb.detail(tools, indicator)

    @app.post("/api/knowledge/indicators/{indicator:path}/reviews")
    def indicator_review(indicator: str, body: IndicatorReviewIn, request: Request):
        who = policy.require(request, "reviewer")
        return kb.review(tools, who, indicator, body.status, body.reason, body.expected_version)

    @app.post("/api/reports")
    async def submit_report(body: ReportIn, request: Request,
                            idempotency_key: str | None = Header(default=None, max_length=100)):
        """GỬI báo tin (lưu nguồn + phát việc cho AI). Khác /api/shield/analyze = chỉ phân tích thử, không lưu."""
        who = policy.require(request, "investigator")
        from app.backend.wallet import persistence as writes
        from app.backend.events import publish
        if body.app_id and not tools.apps([body.app_id]):
            raise HTTPException(422, "Không thấy hồ sơ")
        actor = {"phone": "staff:" + who["user"]}   # khoá chống gửi lặp theo người gửi
        payload = body.model_dump()
        if idempotency_key:
            old = writes.stored(tools, actor, "report", idempotency_key, writes.request_hash(payload))
            if old:
                return old
        analysis = await adapter.analyze_report(body.text)
        ts = vntime_now().isoformat(timespec="seconds")
        with tools.transaction():
            old = writes.replay(tools, actor, "report", idempotency_key, payload)
            if old:
                return old
            rid = "TBN" + uuid4().hex
            tools.run("INSERT INTO reports VALUES (?,?,?,?,?,?)", rid, ts, "", f"Nhân viên ({who['user']})", body.text,
                      json.dumps(analysis, ensure_ascii=False))
            event = publish(tools, "report", rid, body.app_id, ts) if body.app_id else None
            wf.audit(tools, who, "report.submit", rid, app_id=body.app_id, verdict=analysis.get("verdict"))
            out = {"report_id": rid, "verdict": analysis.get("verdict"), "mode": analysis.get("mode"), "event_id": event,
                   "note": None if event else "Chưa gắn hồ sơ — đã lưu nguồn tin, chưa kích hoạt AI điều tra."}
            return writes.remember(tools, actor, "report", idempotency_key, out)
