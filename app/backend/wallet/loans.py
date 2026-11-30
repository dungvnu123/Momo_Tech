from fastapi import Header, Request
from . import persistence as writes
from .runtime import me, now_iso
from .notifications import inbox_add
from .schemas import LoanIn


def current_loan(wallet, acc):
    live = wallet.tools.q(
        "SELECT loan_id, amount, disbursed_at FROM khach_loans WHERE phone=? ORDER BY loan_id DESC LIMIT 1",
        acc["phone"],
    )
    if live:
        return {**live[0], "live": True}
    a = wallet.tools.apps([acc["app_id"]])[0]
    return {"amount": int(a["amount"]), "disbursed_at": a["disbursed_at"], "live": False}


def register(router, wallet):
    @router.post("/loan")
    def take_loan(body: LoanIn, request: Request,
                  idempotency_key: str | None = Header(default=None, max_length=100)):
        acc = me(wallet, request)
        ts = now_iso()
        loan_id, replayed = writes.loan(wallet.tools, acc, body.amount, ts, idempotency_key)
        if replayed:   # gửi lặp cùng key → trả lại khoản vay đã ghi, không báo tin lần hai
            return {"ok": True, "loan_id": loan_id, "replayed": True}
        inbox_add(
            wallet,
            acc["phone"],
            "F1 Vay",
            f"[F1 Vay] Khoan vay {body.amount:,}d da giai ngan ve vi luc {ts[11:16]}. F1 Vay KHONG thu phi giai ngan hay phi xac minh.".replace(
                ",", "."
            ),
            "official",
        )
        return {"ok": True, "loan_id": loan_id}
