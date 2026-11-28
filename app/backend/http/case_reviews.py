import json

from fastapi import HTTPException, Query, Request

from app import db
from app.backend.cases.reviews import add_review, list_reviews, source_records
from app.backend.cases.schemas import ReviewIn
from app.backend.cases.versions import list_versions
from app.backend.staff.accounts import public_user
from app.backend.staff.sessions import current_user
from app.backend.cases.queue import review_queue


def register(app, store, adapter, metadata):
    @app.get("/api/cases/review-queue", tags=["case verification"])
    def queue(
        request: Request,
        pending_only: bool = True,
        limit: int = Query(20, ge=1, le=50),
        offset: int = Query(0, ge=0),
    ):
        if not db.has_table(store.db, "case_versions"):
            raise HTTPException(503, "Chưa nâng cấp schema xác minh")
        user = current_user(request, store)
        return {
            **review_queue(store, pending_only=pending_only, limit=limit, offset=offset),
            "user": public_user(user),
        }

    def available(alert_id):
        if not db.has_table(store.db, "case_reviews"):
            raise HTTPException(503, "Chưa nâng cấp schema xác minh")
        alert = store.alert(alert_id)
        if not alert:
            raise HTTPException(404, "Không thấy cảnh báo")
        return alert

    @app.get("/api/cases/{alert_id}/verification", tags=["case verification"])
    def verification(
        alert_id: str,
        request: Request,
        limit: int = Query(50, ge=1, le=50),
        offset: int = Query(0, ge=0),
    ):
        available(alert_id)
        user = current_user(request, store)
        return {
            **list_reviews(store, alert_id, limit=limit, offset=offset),
            "user": public_user(user),
        }

    @app.get("/api/cases/{alert_id}/versions", tags=["case verification"])
    def versions(
        alert_id: str,
        request: Request,
        limit: int = Query(20, ge=1, le=50),
        offset: int = Query(0, ge=0),
    ):
        available(alert_id)
        current_user(request, store)
        return list_versions(store, alert_id, limit, offset)

    @app.get("/api/cases/{alert_id}/versions/{version_id}", tags=["case verification"])
    def version(alert_id: str, version_id: str, request: Request):
        alert = available(alert_id)
        current_user(request, store)
        rows = store.q(
            "SELECT body FROM case_versions WHERE alert_id=? AND version_id=?", alert_id, version_id
        )
        if not rows:
            raise HTTPException(404, "Không thấy phiên bản kết quả")
        case = json.loads(rows[0]["body"])
        return {
            "version_id": version_id,
            "case": case,
            "source_records": sorted(source_records(case, alert)),
        }

    @app.post("/api/cases/{alert_id}/reviews", tags=["case verification"], status_code=201)
    def review(alert_id: str, body: ReviewIn, request: Request):
        available(alert_id)
        user = current_user(request, store, reviewer=True)
        return add_review(store, alert_id, user, body)
