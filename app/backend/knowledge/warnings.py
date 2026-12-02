from datetime import timedelta

from app.security import vntime_now

RECENT_DAYS = 30


def _targets(indicator):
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
    target = _targets(indicator)
    if target is None:
        return 0
    where, params, contact = target
    since = (vntime_now().replace(microsecond=0) - timedelta(days=RECENT_DAYS)).isoformat()
    phones = {r["phone"] for r in store.q(f"SELECT DISTINCT phone FROM khach_transfers WHERE {where} AND ts >= ?", *params, since)}
    phones |= {r["phone"] for r in store.q("SELECT phone FROM khach_contacts WHERE contact_phone=?", contact)}
    shown = indicator.split(":")[-1]
    if indicator.startswith("account:"):
        provider = indicator.split(":")[-2].upper()
        message = f"Tài khoản {provider} {shown} đã được nhân viên xác minh là tài khoản lừa đảo. Hãy dừng chuyển tiền."
    else:
        message = (f"Nhân viên đã xác minh tin báo về dãy số {shown}. "
                   "Hãy đối chiếu ngân hàng và tên người nhận trên biên lai trước khi chuyển.")
    sent = 0
    for phone in sorted(phones):
        if not store.q("INSERT INTO proactive_warnings (phone, indicator) VALUES (?,?) ON CONFLICT DO NOTHING RETURNING phone",
                       phone, indicator):
            continue   # đã cảnh báo khách này về chỉ báo này rồi
        store.run("INSERT INTO khach_inbox (phone, ts, sender, body, kind) VALUES (?,?,?,?,?)", phone,
                  vntime_now().isoformat(timespec="seconds"), "F1 Vay",
                  f"[F1 Vay] CANH BAO: {message}", "official")
        sent += 1
    return sent
