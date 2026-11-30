import time
from datetime import datetime
from fastapi import Header, HTTPException, Request
from app import security
from app.backend import mock_ai as ai
from . import persistence as writes
from .runtime import me, now_iso
from .notifications import inbox_add, live_alert
from .loans import current_loan
from .decisions import ai_transfer
from .schemas import TransferIn
from app.backend.knowledge.recipients import contact_key, recipient_filter, related_case_count, recipient_reports
from app.graph.normalize import account as recipient_identity


def execute_transfer(wallet, acc: dict, body: TransferIn, source: str = "app") -> dict:
    """Thực hiện giao dịch mô phỏng bằng luật, không gọi LLM."""
    t0 = time.perf_counter()
    ctx = build_ctx(wallet, acc, body)
    chk = {
        **ai.check_transfer(ctx),
        "mode": "luật (mô phỏng)",
        "latency_ms": round((time.perf_counter() - t0) * 1000),
    }
    return commit_transfer(wallet, acc, body, ctx, chk, source)


def build_ctx(wallet, acc: dict, body: TransferIn) -> dict:
    """Ngữ cảnh THẬT tại lúc chuyển. acc cần: phone, app_id, display_name, balance (None = không theo dõi số dư)."""
    to_id = ai.norm_number(body.to_id)
    if not to_id.isdigit():
        raise HTTPException(422, "Số tài khoản/ví chỉ gồm chữ số")
    try:
        recipient_identity(body.to_type, body.to_bank, to_id)
        if not 8 <= len(to_id) <= 19:
            raise ValueError("Invalid length")
        where, args = recipient_filter(body.to_type, body.to_bank, to_id)   # đúng 1 người nhận: loại + ngân hàng + số
        ckey = contact_key(body.to_type, body.to_bank, to_id)
    except ValueError:
        raise HTTPException(
            422, "Cần đúng số tài khoản/ví, loại người nhận và mã ngân hàng"
        ) from None
    if body.save_contact:
        wallet.tools.run(
            "INSERT INTO khach_contacts VALUES (?,?,?,?) ON CONFLICT (phone, contact_phone) DO NOTHING",
            acc["phone"],
            ckey,
            body.to_name,
            now_iso(),
        )
    loan, now = (current_loan(wallet, acc), security.vntime_now())
    exact_reports, unscoped_reports = recipient_reports(
        wallet.tools, body.to_type, body.to_bank, to_id, now.isoformat(timespec="seconds")
    )
    contact = wallet.tools.q(
        "SELECT saved_at FROM khach_contacts WHERE phone=? AND contact_phone=?", acc["phone"], ckey
    )
    prior = wallet.tools.q(
        f"SELECT COUNT(*) AS n FROM khach_transfers WHERE phone=? AND {where} AND status='done'",
        acc["phone"],
        *args,
    )[0]["n"]
    prior += wallet.tools.q(
        f"SELECT COUNT(*) AS n FROM transfers WHERE from_wallet=? AND {where}", acc["phone"], *args
    )[0]["n"]
    ctx = {
        "amount": body.amount,
        "loan_amount": loan["amount"],
        "loan_id": loan.get("loan_id"),
        "minutes_after_disbursal": round(
            (now - datetime.fromisoformat(loan["disbursed_at"])).total_seconds() / 60
        ),
        "to_name_matches_borrower": ai.plain(body.to_name).upper()
        == ai.plain(acc["display_name"]).upper(),
        "recipient_in_contacts": bool(contact),
        "contact_saved_minutes_ago": round(
            (now - datetime.fromisoformat(contact[0]["saved_at"])).total_seconds() / 60
        )
        if contact
        else None,
        "prior_transfers_to_recipient": prior,
        "simo_flag": bool(wallet.tools.q(f"SELECT 1 FROM simo_list WHERE {where}", *args)),
        "to_wallet_age_days": None,
        "note": body.note,
        "times_reported": exact_reports,
        "unscoped_report_count": unscoped_reports,
        "balance": acc.get("balance"),
        "to_id": to_id,
        "coached": body.coached,
        "unverified_case_count": related_case_count(
            wallet.tools, body.to_type, body.to_bank, to_id
        ),
        "ring_case": (
            wallet.tools.q(
                f"SELECT cid, verdict, n_senders FROM ring_accounts WHERE {where} ORDER BY n_senders DESC LIMIT 1",
                *args,
            )
            or [None]
        )[0],
    }
    return ctx


def commit_transfer(
    wallet, acc: dict, body: TransferIn, ctx: dict, chk: dict, source: str = "app", key: str | None = None
) -> dict:
    """Thiên La là TRỢ LÝ: không tự chặn tiền. warn/hold = khuyến nghị — khách thấy cảnh báo và TỰ quyết (xác nhận
    hoặc huỷ). Rủi ro cao ("hold") mà khách vẫn chuyển → giao dịch được ĐÁNH DẤU + đội rủi ro nhận cảnh báo."""
    if body.coached:
        chk = {
            **chk,
            "decision": "hold",
            "reasons": [
                "Bạn cho biết đang có người hướng dẫn chuyển khoản này — dấu hiệu lừa đảo điển hình."
            ]
            + chk["reasons"],
            "message_for_customer": "Rủi ro rất cao. Ngân hàng, công an, FinVay KHÔNG BAO GIỜ hướng dẫn bạn chuyển tiền qua điện thoại hay mạng xã hội. Chúng tôi khuyên bạn HUỶ giao dịch này.",
        }
    chk = {**chk, "risk_score": ai.risk_score(chk["decision"], chk["reasons"]),
           "scenario_checks": ai.scenario_checks(ctx) if chk["decision"] != "allow" else []}
    if chk["decision"] in ("warn", "hold") and (not body.confirm):   # khuyến nghị → khách tự quyết
        intent = writes.create_intent(wallet.tools, acc, body, ctx["to_id"]) if source == "app" else None
        return {**chk, "needs_confirm": True, "intent_id": intent, "context": ctx}

    def notify(transfer_id):
        inbox_add(
            wallet,
            acc["phone"],
            "FinVay",
            "[FinVay] CANH BAO: giao dich Quy khach vua thuc hien duoc danh dau RUI RO CAO. Neu co nguoi huong dan Quy khach vay roi chuyen tien, do la lua dao — lien he ngay tong dai chinh thuc trong ung dung va ngan hang nhan de duoc ho tro.",
            "official",
        )
        where = "trực tiếp từ app" if source == "app" else "(mô phỏng)"
        return live_alert(
            wallet,
            "transfer",
            acc["app_id"],
            f"Đánh dấu rủi ro cao: giao dịch {body.amount:,} đ {where}, khách vẫn chuyển — {(chk['reasons'][0] if chk['reasons'] else '')}".replace(
                ",", "."
            ),
            "; ".join(chk["reasons"]),
            "khan",
            0.9 if ctx["ring_case"] else 0.8 if ctx["simo_flag"] or ctx["times_reported"] else 0.65,
            ["shared_recipient"]
            if ctx["ring_case"]
            else ["simo"]
            if ctx["simo_flag"]
            else ["fast_out_stranger"],
            n_reports=ctx["times_reported"],
            transfer_id=transfer_id,
        )

    return writes.transfer(wallet.tools, acc, body, ctx, chk, source, now_iso(), notify, key)


def register(router, wallet):
    @router.post("/transfer")
    async def transfer(body: TransferIn, request: Request,
                       idempotency_key: str | None = Header(default=None, max_length=100)):
        acc = me(wallet, request)
        if idempotency_key:   # gửi lặp sau khi đã ghi → trả kết quả cũ ngay (không gọi AI, không vấp số dư đã trừ)
            old = writes.stored(wallet.tools, acc, "transfer", idempotency_key, writes.request_hash(body.model_dump()))
            if old:
                return old
        if body.amount > acc["balance"]:
            raise HTTPException(400, "Số dư không đủ")
        if body.confirm:   # xác nhận phải đúng nội dung đã được cảnh báo; vẫn chấm lại vì dữ liệu có thể đã đổi
            writes.check_intent(wallet.tools, acc, body, ai.norm_number(body.to_id))
        t0 = time.perf_counter()
        ctx = build_ctx(wallet, acc, body)
        chk = await ai_transfer(wallet, ctx)
        return commit_transfer(
            wallet, acc, body, ctx, {**chk, "latency_ms": round((time.perf_counter() - t0) * 1000)},
            key=idempotency_key,
        )

    @router.get("/transfers")
    def history(request: Request, limit: int = 50, before: int = 0):
        """Mới nhất trước; trang sau: before = tx_id cuối trang trước."""
        acc = me(wallet, request)
        return wallet.tools.q(
            "SELECT tx_id, ts, to_name, to_bank, to_id, amount, note, decision, status FROM khach_transfers "
            "WHERE phone=? AND (?=0 OR tx_id<?) ORDER BY tx_id DESC LIMIT ?",
            acc["phone"], before, before, max(1, min(limit, 200)),
        )
