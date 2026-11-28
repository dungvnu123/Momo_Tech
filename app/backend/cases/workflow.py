"""Người xử lý vụ việc: trạng thái nghiệp vụ (độc lập với verdict AI), review bất biến, audit theo người.

- Trạng thái + người phụ trách có `version`: cập nhật phải gửi version đang thấy → lệch thì 409, không âm thầm ghi đè nhau.
- Review chỉ thêm, không sửa/xoá; gắn run điều tra đã xem + mã bằng chứng. Chạy lại AI không đụng tới bảng này.
- Đóng vụ việc KHÔNG có nghĩa đã giải tỏa/chuyển tiền — không có hành động tài chính nào ở đây.
"""

import json

from fastapi import HTTPException

STATUSES = ("open", "in_review", "needs_information", "closed")
DECISIONS = ("confirmed_risk", "false_positive", "needs_information")


def audit(store, who, action, obj, **detail):
    store.run("INSERT INTO audit_events (actor, role, action, object, detail) VALUES (?,?,?,?,?)",
              who["user"], who["role"], action, obj, json.dumps(detail, ensure_ascii=False))


def workflow(store, alert_id):
    row = store.q("SELECT status, assignee, version, updated_by, updated_at::text AS updated_at FROM case_workflow WHERE alert_id=?",
                  alert_id)
    current = row[0] if row else {"status": "open", "assignee": None, "version": 0, "updated_by": None, "updated_at": None}
    history = store.q("SELECT version, status, assignee, reason, actor, at::text AS at FROM case_workflow_history "
                      "WHERE alert_id=? ORDER BY id DESC LIMIT 50", alert_id)
    return {**current, "history": history}


def update_workflow(store, who, alert_id, expected_version, status=None, assignee=None, reason=""):
    if status is not None and status not in STATUSES:
        raise HTTPException(422, "Trạng thái không hợp lệ")
    with store.transaction():
        row = store.q("SELECT status, assignee, version FROM case_workflow WHERE alert_id=? FOR UPDATE", alert_id)
        current = row[0] if row else {"status": "open", "assignee": None, "version": 0}
        if current["version"] != expected_version:
            raise HTTPException(409, f"Vụ việc vừa được người khác cập nhật (phiên bản {current['version']}) — tải lại rồi thử")
        new = {"status": status or current["status"],
               "assignee": current["assignee"] if assignee is None else (assignee or None),
               "version": current["version"] + 1}
        if row:
            store.run("UPDATE case_workflow SET status=?, assignee=?, version=?, updated_by=?, updated_at=now() WHERE alert_id=?",
                      new["status"], new["assignee"], new["version"], who["user"], alert_id)
        else:   # 2 người cùng tạo bản đầu tiên → khoá chính chặn người sau (lỗi 409 bên dưới)
            if store.q("INSERT INTO case_workflow (alert_id, status, assignee, version, updated_by) VALUES (?,?,?,?,?) "
                       "ON CONFLICT DO NOTHING RETURNING alert_id",
                       alert_id, new["status"], new["assignee"], new["version"], who["user"]) == []:
                raise HTTPException(409, "Vụ việc vừa được người khác cập nhật — tải lại rồi thử")
        store.run("INSERT INTO case_workflow_history (alert_id, version, status, assignee, reason, actor) VALUES (?,?,?,?,?,?)",
                  alert_id, new["version"], new["status"], new["assignee"], reason, who["user"])
        audit(store, who, "workflow.update", alert_id, **new, reason=reason)
    return workflow(store, alert_id)


def reviews(store, alert_id):
    rows = store.q("SELECT review_id, run_id, decision, reason, evidence_ids, actor, role, created_at::text AS created_at "
                   "FROM case_reviews WHERE alert_id=? ORDER BY review_id DESC", alert_id)
    return [{**r, "evidence_ids": json.loads(r["evidence_ids"])} for r in rows]


def add_review(store, who, alert_id, decision, reason, run_id=None, evidence_ids=()):
    if decision not in DECISIONS:
        raise HTTPException(422, "Kết luận không hợp lệ")
    if not reason.strip():
        raise HTTPException(422, "Cần ghi lý do")
    with store.transaction():
        if run_id and not store.q("SELECT 1 FROM investigation_runs WHERE run_id=? AND alert_id=?", run_id, alert_id):
            raise HTTPException(422, "Phiên điều tra không thuộc cảnh báo này")
        review_id = store.q("INSERT INTO case_reviews (alert_id, run_id, decision, reason, evidence_ids, actor, role) "
                            "VALUES (?,?,?,?,?,?,?) RETURNING review_id", alert_id, run_id, decision, reason.strip(),
                            json.dumps(list(evidence_ids)), who["user"], who["role"])[0]["review_id"]
        audit(store, who, "review.add", alert_id, review_id=review_id, decision=decision, run_id=run_id)
    return reviews(store, alert_id)[0]
