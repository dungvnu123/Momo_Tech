"""Case persistence and bank-scoped, unverified recipient links."""

import json

from app import db
from app.graph.normalize import account
from .versions import save_version


def persist_case(store, alert, case):
    with store.transaction():
        save_version(store, alert["alert_id"], case)
        # Phát hiện đường dây là việc của luật/đồ thị (đo: 58/58 kẻ gian); Thám tử AI hay trả "chưa đủ dữ liệu".
        # AI inconclusive KHÔNG ghi đè kết luận chắc chắn đã có — bản AI vẫn lưu ở case_versions để nhân viên xem/xác minh.
        if case["verdict"] == "inconclusive":
            old = store.q("SELECT verdict FROM cases WHERE alert_id=?", alert["alert_id"])
            if old and old[0]["verdict"] in ("fraud_ring", "victims", "benign"):
                return
        store.run(
            "INSERT OR REPLACE INTO cases VALUES (?,?,?,?,?,?)",
            alert["alert_id"],
            alert["cid"],
            case["verdict"],
            json.dumps(case["members"]),
            json.dumps(case["victims"]),
            json.dumps(case, ensure_ascii=False),
        )
        store.run(
            "UPDATE alerts SET verdict=?,case_conf=? WHERE alert_id=?",
            case["verdict"],
            case["confidence"],
            alert["alert_id"],
        )
        if not db.has_table(store.db, "ai_case_recipients"):
            return
        from app.backend.agent_tools import BackendAgentTools
        from app.backend.evidence.transactions import transaction_rows

        store.run("DELETE FROM ai_case_recipients WHERE alert_id=?", alert["alert_id"])
        links = {}
        for row in transaction_rows(BackendAgentTools(store, alert)):
            try:
                key = account(row["to_type"], row["to_bank"], row["to_id"])
            except ValueError:
                continue
            links.setdefault(key, set()).add(row["application_id"])
        for key, ids in links.items():
            store.run(
                "INSERT INTO ai_case_recipients (alert_id,recipient_key,app_ids,assessment,mode) VALUES (?,?,?,?,?)",
                alert["alert_id"],
                key,
                json.dumps(sorted(ids)),
                json.dumps(case.get("cluster_assessment")),
                case.get("mode", "unknown"),
            )
