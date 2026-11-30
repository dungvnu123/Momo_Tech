import json
from uuid import uuid4

from fastapi import HTTPException

from app.agents.investigation.assessments import observed_records


def source_records(case, alert):
    records = {"apps:" + app_id for app_id in alert["app_ids"]}
    for step in case.get("tool_steps", []):
        if step.get("result", {}).get("ok"):
            data = step["result"].get("data", {})
            records.update(
                ref for ref in observed_records(data) if not ref.startswith("case_reviews:")
            )
    return records


def list_reviews(store, alert_id, *, limit=50, offset=0):
    rows = store.q(
        "SELECT r.*,u.display_name FROM case_reviews r JOIN staff_users u ON u.user_id=r.reviewer_id "
        "WHERE r.alert_id=? ORDER BY r.revision DESC LIMIT ? OFFSET ?",
        alert_id,
        limit + 1,
        offset,
    )
    items = [
        {
            **r,
            "created_at": r["created_at"].isoformat(),
            "evidence_refs": json.loads(r["evidence_refs"]),
        }
        for r in rows[:limit]
    ]
    revision = store.q(
        "SELECT COALESCE(MAX(revision),0) AS n FROM case_reviews WHERE alert_id=?", alert_id
    )[0]["n"]
    return {
        "items": items,
        "revision": revision,
        "next_offset": offset + limit if len(rows) > limit else None,
    }


def add_review(store, alert_id, user, body):
    with store.transaction():
        if not store.q("SELECT alert_id FROM alerts WHERE alert_id=? FOR UPDATE", alert_id):
            raise HTTPException(404, "Không thấy cảnh báo")
        alert = store.alert(alert_id)
        rows = store.q(
            "SELECT body FROM case_versions WHERE version_id=? AND alert_id=?",
            body.version_id,
            alert_id,
        )
        if not rows:
            raise HTTPException(404, "Không thấy phiên bản kết quả của cảnh báo này")
        case = json.loads(rows[0]["body"])
        if case.get("mode") != "deepseek" or case.get("status") != "completed":
            raise HTTPException(
                409, "Chỉ xác minh kết quả Agent đã hoàn thành; bản demo/lỗi không phải kết quả AI"
            )
        if not set(body.evidence_refs) <= source_records(case, alert):
            raise HTTPException(422, "Mã nguồn không thuộc bằng chứng của phiên bản đang xác minh")
        revision = store.q(
            "SELECT COALESCE(MAX(revision),0) AS n FROM case_reviews WHERE alert_id=?", alert_id
        )[0]["n"]
        if revision != body.expected_revision:
            raise HTTPException(409, "Đã có kết quả xác minh mới; tải lại trước khi gửi")
        review_id = uuid4().hex
        store.run(
            "INSERT INTO case_reviews(review_id,alert_id,version_id,reviewer_id,revision,outcome,reason,evidence_refs,share_with_agent) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            review_id,
            alert_id,
            body.version_id,
            user["user_id"],
            revision + 1,
            body.outcome,
            body.reason,
            json.dumps(sorted(set(body.evidence_refs))),
            body.share_with_agent,
        )
    return {"review_id": review_id, "revision": revision + 1}
