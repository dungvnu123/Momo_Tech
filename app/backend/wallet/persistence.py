"""Transactional wallet writes and their outbox notifications."""

import hashlib
import json
from uuid import uuid4

from fastapi import HTTPException

from app.backend.events import publish


def request_hash(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def replay(store, acc, operation, key, payload):
    """Kết quả đã lưu của (tài khoản, thao tác, key); None nếu chưa có. Cùng key mà khác nội dung → 409.
    Gọi trong transaction ghi nghiệp vụ: INSERT giữ chỗ key — request đồng thời cùng key phải chờ transaction
    đầu commit rồi đọc lại kết quả, không ghi lần hai."""
    if not key:
        return None
    digest = request_hash(payload)
    if store.q("INSERT INTO idempotency_requests (phone,operation,key,request_hash) VALUES (?,?,?,?) "
               "ON CONFLICT DO NOTHING RETURNING key", acc["phone"], operation, key, digest):
        return None
    return stored(store, acc, operation, key, digest)


def stored(store, acc, operation, key, digest):
    row = store.q("SELECT request_hash, response FROM idempotency_requests WHERE phone=? AND operation=? AND key=?",
                  acc["phone"], operation, key)
    if not row:
        return None
    if row[0]["request_hash"] != digest:
        raise HTTPException(409, "Idempotency-Key đã dùng cho một yêu cầu khác")
    return json.loads(row[0]["response"]) if row[0]["response"] else None


def remember(store, acc, operation, key, response):
    if key:
        store.run("UPDATE idempotency_requests SET response=? WHERE phone=? AND operation=? AND key=?",
                  json.dumps(response, ensure_ascii=False), acc["phone"], operation, key)
    return response


INTENT_TTL_MINUTES = 15


def intent_hash(body, to_id):
    """Nội dung cốt lõi đã được chấm: đổi bất kỳ trường nào (kể cả người nhận/ngân hàng/số tiền/nội dung) phải chấm lại."""
    return request_hash({"to_type": body.to_type, "to_bank": body.to_bank.strip().upper(), "to_id": to_id,
                         "to_name": body.to_name, "amount": body.amount, "note": body.note})


def create_intent(store, acc, body, to_id):
    intent_id = "TI" + uuid4().hex
    store.run("INSERT INTO transfer_intents (intent_id, phone, request_hash, expires_at) "
              f"VALUES (?,?,?, now() + interval '{INTENT_TTL_MINUTES} minutes')",
              intent_id, acc["phone"], intent_hash(body, to_id))
    return intent_id


def check_intent(store, acc, body, to_id):
    """Bước xác nhận: intent phải của đúng tài khoản, còn hạn, chưa thực thi và CÙNG nội dung đã chấm."""
    row = store.q("SELECT request_hash, status, expires_at > now() AS live FROM transfer_intents WHERE intent_id=? AND phone=?",
                  body.intent_id, acc["phone"]) if body.intent_id else []
    if not row:
        raise HTTPException(409, "Xác nhận không gắn với cảnh báo nào — gửi lại để kiểm tra")
    if row[0]["status"] != "pending":
        raise HTTPException(409, "Giao dịch này đã được thực hiện")
    if not row[0]["live"]:
        raise HTTPException(409, "Cảnh báo đã hết hạn — gửi lại để kiểm tra")
    if row[0]["request_hash"] != intent_hash(body, to_id):
        raise HTTPException(409, "Nội dung giao dịch đã thay đổi sau cảnh báo — cần kiểm tra lại")


def loan(store, acc, amount, ts, key=None):
    """Trả (loan_id, replayed)."""
    with store.transaction():
        old = replay(store, acc, "loan", key, {"amount": amount})
        if old:
            return old["loan_id"], True
        row = store.q(
            "INSERT INTO khach_loans (phone,app_id,amount,disbursed_at) VALUES (?,?,?,?) RETURNING loan_id",
            acc["phone"],
            acc["app_id"],
            amount,
            ts,
        )[0]
        store.run("UPDATE khach_accounts SET balance=balance+? WHERE phone=?", amount, acc["phone"])
        publish(store, "loan", "KL" + str(row["loan_id"]), acc["app_id"], ts)
        remember(store, acc, "loan", key, {"loan_id": row["loan_id"]})
    return row["loan_id"], False


def report(store, acc, msg_id, text, result, ts, notify):
    with store.transaction():
        message = store.q(
            "SELECT report_id FROM khach_inbox WHERE msg_id=? AND phone=? FOR UPDATE",
            msg_id,
            acc["phone"],
        )[0]
        if message["report_id"]:
            return json.loads(
                store.q("SELECT analysis FROM reports WHERE report_id=?", message["report_id"])[0][
                    "analysis"
                ]
            )
        rid = "TBL" + uuid4().hex
        store.run(
            "INSERT INTO reports VALUES (?,?,?,?,?,?)",
            rid,
            ts,
            acc["phone"],
            "App FinVay",
            text,
            json.dumps(result, ensure_ascii=False),
        )
        store.run(
            "UPDATE khach_inbox SET reported_verdict=?,is_read=TRUE,report_id=? WHERE msg_id=?",
            result["verdict"],
            rid,
            msg_id,
        )
        alert_id = notify() if result["verdict"] != "safe" else None
        publish(store, "report", rid, acc["app_id"], ts, alert_id=alert_id)
    return result


def transfer(store, acc, body, ctx, decision, source, ts, notify, key=None):
    status = "done"   # trợ lý không giữ tiền: khách đã xác nhận thì thực hiện; rủi ro cao chỉ được đánh dấu (decision='hold')
    flagged = decision["decision"] == "hold"
    with store.transaction():
        old = replay(store, acc, "transfer", key, body.model_dump())
        if old:
            return old
        if source == "app" and status == "done":
            updated = store.q(
                "UPDATE khach_accounts SET balance=balance-? WHERE phone=? AND balance>=? RETURNING phone",
                body.amount,
                acc["phone"],
                body.amount,
            )
            if not updated:
                raise HTTPException(400, "Số dư không đủ tại thời điểm thực hiện giao dịch")
        tx_id = store.q(
            "INSERT INTO khach_transfers (phone,ts,to_type,to_id,to_bank,to_name,amount,note,decision,reasons,status,app_id,loan_id,context) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING tx_id",
            acc["phone"],
            ts,
            body.to_type,
            ctx["to_id"],
            body.to_bank.strip().upper(),
            body.to_name,
            body.amount,
            body.note,
            decision["decision"],
            json.dumps(decision["reasons"], ensure_ascii=False),
            status,
            acc["app_id"],
            ctx.get("loan_id"),
            json.dumps(ctx, ensure_ascii=False),
        )[0]["tx_id"]
        transfer_id = "KT" + str(tx_id)
        if body.intent_id and source == "app":   # 1 intent chỉ thực thi 1 lần, kể cả khi đến bằng key xác nhận khác
            if not store.q("UPDATE transfer_intents SET status='executed', transfer_id=? "
                           "WHERE intent_id=? AND phone=? AND status='pending' AND expires_at > now() RETURNING intent_id",
                           transfer_id, body.intent_id, acc["phone"]):
                raise HTTPException(409, "Giao dịch này đã được thực hiện")
        alert_id = notify(transfer_id) if flagged else None
        publish(
            store,
            "transfer",
            transfer_id,
            acc["app_id"],
            ts,
            alert_id=alert_id,
            simulated=source == "sim",
        )
        return remember(store, acc, "transfer", key,
                        {**decision, "status": status, "flagged": flagged, "transfer_id": transfer_id, "context": ctx})
