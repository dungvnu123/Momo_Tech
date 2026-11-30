"""Người xử lý vụ việc: trạng thái nghiệp vụ (độc lập với verdict AI) + phân công, audit theo người.

- Trạng thái + người phụ trách có `version`: cập nhật phải gửi version đang thấy → lệch thì 409, không âm thầm ghi đè nhau.
- Xác minh kết quả Agent (review bất biến theo phiên bản) ở cases/reviews.py.
- Đóng vụ việc KHÔNG có nghĩa đã giải tỏa/chuyển tiền — không có hành động tài chính nào ở đây.
"""

import json

from fastapi import HTTPException

STATUSES = ("open", "in_review", "needs_information", "closed")


def audit(store, who, action, obj, **detail):
    store.run("INSERT INTO audit_events (actor_id, actor, role, action, object, detail) VALUES (?,?,?,?,?,?)",
              who.get("user_id"), who["user"], who["role"], action, obj, json.dumps(detail, ensure_ascii=False))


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
