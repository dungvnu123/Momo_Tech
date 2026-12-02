from fastapi import HTTPException, Request
from app.backend import mock_ai as ai
from .runtime import me, now_iso
from app.backend.knowledge.recipients import indicator_states, recipient_filter, related_case_count, recipient_reports


def times_reported(wallet, ids):
    from app.backend.http.common import times_reported as count

    return count(wallet.tools, ids)


def register(router, wallet):
    @router.get("/lookup")
    def lookup(to_id: str, request: Request, to_type: str = "bank", to_bank: str = ""):
        """Tra cứu người nhận TRƯỚC khi chuyển. Chỉ trả nhãn mức độ — không lộ mã vụ/số hồ sơ đang điều tra."""
        me(wallet, request)
        to_id = ai.norm_number(to_id)
        if not to_id.isdigit() or not 8 <= len(to_id) <= 19:
            raise HTTPException(422, "Số tài khoản/ví chỉ gồm 8–19 chữ số")
        n = times_reported(wallet, [to_id])
        unscoped = n
        related = 0
        scoped = bool(to_bank or to_type == "momo_wallet")
        where, args = "to_id=?", [to_id]   # chưa có ngân hàng → chỉ khớp được theo dãy số, ghi rõ ở nhãn
        if scoped:
            try:
                related = related_case_count(wallet.tools, to_type, to_bank, to_id)
                n, unscoped = recipient_reports(wallet.tools, to_type, to_bank, to_id, now_iso())
                where, args = recipient_filter(to_type, to_bank, to_id)
            except ValueError:
                raise HTTPException(422, "Cần đúng loại người nhận và mã ngân hàng") from None
        hint = "" if scoped else " (cùng dãy số — chưa chọn ngân hàng nên chưa chắc đúng người nhận)"
        labels = [
            text
            for on, text in (
                (
                    wallet.tools.q(f"SELECT 1 FROM ring_accounts WHERE {where}", *args),
                    "Liên quan tới đường dây gian lận đang được điều tra" + hint,
                ),
                (
                    wallet.tools.q(f"SELECT 1 FROM simo_list WHERE {where}", *args),
                    "Nằm trong danh sách nghi gian lận của hệ thống SIMO (NHNN)" + hint,
                ),
                (n, f"Có {n} tin báo liên quan người nhận" if scoped else f"Có {n} tin báo trùng dãy số. Cần đối chiếu ngân hàng."),
            )
            if on
        ]
        if scoped:
            exact_state, number_state = indicator_states(wallet.tools, to_type, to_bank, to_id)
            if exact_state == "verified":
                labels.insert(0, "Đã được nhân viên xác minh là tài khoản lừa đảo")
            elif number_state == "verified":
                labels.insert(0, "Nhân viên đã xác minh tin báo về dãy số này. Cần đối chiếu ngân hàng và người nhận.")
        if related:
            labels.append("Có liên kết tới vụ việc AI đề nghị kiểm tra; chưa xác minh là lừa đảo")
        if (to_bank or to_type == "momo_wallet") and unscoped:
            labels.append(
                "Có tin báo cùng dãy số nhưng chưa xác định đúng ngân hàng/loại người nhận"
            )
        return {
            "risky": bool(labels),
            "labels": labels,
            "unverified_case_count": related,
            "exact_report_count": n if to_bank or to_type == "momo_wallet" else 0,
            "unscoped_report_count": unscoped,
        }
