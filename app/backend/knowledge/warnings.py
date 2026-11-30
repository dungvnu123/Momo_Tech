"""Cảnh báo chủ động: chỉ báo vừa được NGƯỜI DUYỆT xác minh là lừa đảo → báo ngay cho khách đã lưu số đó trong danh bạ
hoặc đã chuyển tiền tới đó gần đây, thay vì chờ họ bấm chuyển lần nữa mới bị chặn.

Chỉ chạy khi trạng thái = verified (không dùng tin báo chưa xác minh hay nhận định AI). Mỗi khách nhận 1 lần / chỉ báo.
"""

from datetime import timedelta

from app.security import vntime_now

RECENT_DAYS = 30


def _targets(indicator):
    """(điều kiện SQL trên khach_transfers, tham số, khoá danh bạ) cho 1 chỉ báo; None nếu chỉ báo không phải tài khoản/ví."""
    if indicator.startswith("account:bank:"):
        _, _, bank, number = indicator.split(":", 3)
        return "to_type='bank' AND upper(to_bank)=? AND to_id=?", [bank, number], indicator
    if indicator.startswith("account:momo:"):
        phone = indicator.rsplit(":", 1)[1]
        return "to_type='momo_wallet' AND to_id=?", [phone], phone
    if indicator.startswith(("number:", "phone:")):   # tin báo cũ chưa rõ ngân hàng → khớp theo dãy số (ghi rõ trong tin)
        number = indicator.split(":", 1)[1]
        return "to_id=?", [number], number
    return None


def warn_customers(store, indicator):
    """Gửi tin cảnh báo; trả số khách đã báo lần này."""
    target = _targets(indicator)
    if target is None:
        return 0
    where, params, contact = target
    since = (vntime_now().replace(microsecond=0) - timedelta(days=RECENT_DAYS)).isoformat()
    phones = {r["phone"] for r in store.q(f"SELECT DISTINCT phone FROM khach_transfers WHERE {where} AND ts >= ?", *params, since)}
    phones |= {r["phone"] for r in store.q("SELECT phone FROM khach_contacts WHERE contact_phone=?", contact)}
    shown = indicator.split(":")[-1]
    scope = "" if indicator.startswith("account:") else " (tin bao chua ghi ro ngan hang - kiem tra ky neu so trung)"
    sent = 0
    for phone in sorted(phones):
        if not store.q("INSERT INTO proactive_warnings (phone, indicator) VALUES (?,?) ON CONFLICT DO NOTHING RETURNING phone",
                       phone, indicator):
            continue   # đã cảnh báo khách này về chỉ báo này rồi
        store.run("INSERT INTO khach_inbox (phone, ts, sender, body, kind) VALUES (?,?,?,?,?)", phone,
                  vntime_now().isoformat(timespec="seconds"), "FinVay",
                  f"[FinVay] CANH BAO: tai khoan/so {shown} ma Quy khach da luu hoac tung chuyen tien da duoc XAC MINH la lua dao{scope}. "
                  "Khong chuyen them tien. Neu da bi yeu cau vay/chuyen tien, hay bao lua dao trong ung dung.", "official")
        sent += 1
    return sent
