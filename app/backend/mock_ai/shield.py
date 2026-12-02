import re

from app.ai.shield.indicators import canonical_indicator
from app.ai.shield.receivers import qualified_indicators, receiver_mentions, unresolved_receivers
from app.ai.shield.schemas import Indicator

from .constants import (HYPOTHETICAL_OR_THIRD_PARTY, INJECTION, LEGIT_HINT, MODE, NEGATED_PAYMENT,
                        OFFICIAL, OFFICIAL_PAY_PAGE, OTP_ASK, PAY_TO_WITHDRAW, QUOTED_TEXT, SCAM_HINT, VICTIM_HINT)
from .indicators import extract_indicators, official_pay_link, plain
from .shield_signals import assess


def _reports_personal_loss(text):
    narrative = QUOTED_TEXT.sub(' ', text)
    return any(not HYPOTHETICAL_OR_THIRD_PARTY.search(narrative[:match.start()])
               for match in VICTIM_HINT.finditer(narrative))


def _requires_payment_to_withdraw(text):
    # Keep a denial and the next positive demand distinct. Decimal points in amounts stay in the clause.
    clauses = re.split(r'[!?;\n]|\.(?!\d)', text)
    return any(PAY_TO_WITHDRAW.search(NEGATED_PAYMENT.sub(' ', clause)) for clause in clauses)


BRAND_OR_LOAN = re.compile(r'\b(?:f1 ?vay|khoan vay|nhac no|thu no|thu hoi no|qua han|den han)\b')

_PRETEXT_TEXT = {
    "authority": 'Giả danh cơ quan, ngân hàng hoặc nhân viên hỗ trợ để đòi tiền/thông tin — cơ quan thật không làm việc qua tin nhắn kiểu này.',
    "collection": f'Đòi trả nợ/tất toán qua tài khoản cá nhân — {OFFICIAL} chỉ thu tiền trong ứng dụng.',
    "easy_loan": 'Mời vay dễ, không thế chấp nhưng đòi phí trước — tổ chức tín dụng thật không thu phí kiểu này.',
    "emergency": 'Viện cớ người thân gặp nạn để giục chuyển tiền gấp — hãy gọi trực tiếp cho người thân để xác minh.',
    "fee_gate": 'Đòi đóng phí, thuế, tiền cọc trước mới cho nhận tiền/giải ngân — dấu hiệu lừa đảo điển hình.',
    "reward": 'Hứa quà, hoàn tiền, lãi cao hoặc việc nhẹ lương cao rồi đòi chuyển tiền trước.',
    "takeover": 'Tài khoản bị chiếm hoặc giả mạo để mượn tiền.',
    "threat": 'Dọa khóa, phạt, triệu tập hoặc hối thúc trong thời hạn ngắn để ép chuyển tiền.',
}


def analyze_report(text: str, sender_verified: bool=False) -> dict:
    t = plain(text[:2000])
    ind = extract_indicators(t)
    reasons = []
    injection = INJECTION.search(t)
    if injection:
        reasons.append('Tin chứa câu tìm cách ra lệnh cho hệ thống kiểm duyệt — dấu hiệu lừa đảo, bị bỏ qua.')
    narrative = t.casefold()
    sig = assess(narrative)
    is_victim = _reports_personal_loss(narrative) or sig["victim"]
    pay_to_withdraw = _requires_payment_to_withdraw(narrative)
    scam_hint = SCAM_HINT.search(t)
    has_target = bool(ind['accounts'] or ind['phones'] or ind['urls'])
    strong_ask = sig["asks"] & {"credential", "remote", "authorize"}
    money_ask = sig["asks"] & {"payment", "link", "contact"}
    numeric_solicitation = (ind['accounts'] or ind['phones']) and scam_hint and (sig["pretexts"] or strong_ask)
    # Link lạ + bất kỳ lời yêu cầu hay cái cớ nào → nghi lừa (câu chữ có thể vòng vo, link thì không giả được)
    suspect_link = ind['urls'] and (scam_hint or OTP_ASK.search(t) or sig["asks"] or sig["pretexts"])
    if is_victim:
        reasons.append('Người gửi kể mình hoặc người thân đã bị lừa, mất tiền hoặc làm theo kẻ gian. Giao dịch cần được kiểm tra.')
    if pay_to_withdraw:
        reasons.append('Tin nhắn yêu cầu trả thêm tiền mới được rút vốn hoặc nhận lại tiền. Đây là dấu hiệu lừa đảo.')

    if is_victim or pay_to_withdraw:
        verdict, conf = ('scam', 0.85) if numeric_solicitation or suspect_link or has_target else ('suspicious', 0.8)
    elif sender_verified and (not (ind['accounts'] or ind['urls'])) and not injection:
        verdict, conf = ('safe', 0.95)
        reasons.append(f'Tin đến từ kênh chính thức đã xác thực của {OFFICIAL}, không chứa tài khoản hay đường link lạ.')
    elif LEGIT_HINT.search(t) and (not (ind['accounts'] or ind['phones'][1:])) and not injection and not strong_ask:
        verdict, conf = ('safe', 0.8)
        reasons.append(f'Khớp mẫu tin chính thức của {OFFICIAL}: không yêu cầu chuyển khoản cá nhân.')
    elif official_pay_link(t) and not (ind['accounts'] or ind['urls'] or strong_ask or injection):
        # Nhắc nợ (kể cả đơn vị thu nợ được thuê) chỉ dẫn về trang thu tiền chính thức, không kèm tài khoản cá nhân hay link lạ
        verdict, conf = ('safe', 0.85)
        reasons.append(f'Chỉ hướng dẫn thanh toán qua trang thu tiền chính thức {OFFICIAL_PAY_PAGE} của {OFFICIAL}, '
                       'không kèm tài khoản cá nhân hay đường link lạ.')
    elif ind['accounts'] and "payment" in sig["asks"] and BRAND_OR_LOAN.search(narrative):
        verdict, conf = ('scam', 0.85)
        reasons.append(f'Nhân danh {OFFICIAL}/khoản vay nhưng đòi chuyển vào tài khoản cá nhân — {OFFICIAL} chỉ thu tiền '
                       f'trong ứng dụng hoặc tại {OFFICIAL_PAY_PAGE}.')
    elif strong_ask:
        verdict, conf = ('scam', 0.85)
        if "credential" in strong_ask:
            reasons.append('Đòi cung cấp mã OTP, mật khẩu hoặc thông tin thẻ — tổ chức thật không bao giờ hỏi những thứ này.')
        if "remote" in strong_ask:
            reasons.append('Dụ cài ứng dụng lạ, cấp quyền điều khiển máy hoặc bấm mã lệnh — kẻ gian có thể chiếm thiết bị.')
        if "authorize" in strong_ask:
            reasons.append('Dụ bấm duyệt một lệnh trừ tiền hoặc khoản vay với cớ "để nhận tiền/kích hoạt" — duyệt là tiền đi ra, không phải về.')
    elif (money_ask and sig["pretexts"]) or numeric_solicitation or injection:
        verdict, conf = ('scam', 0.8)
        first = next(iter(sorted(sig["pretexts"])), None)
        reasons.append(_PRETEXT_TEXT.get(first)
                       or f'Yêu cầu chuyển tiền vào tài khoản/ví cá nhân — {OFFICIAL} chỉ thu tiền trong ứng dụng.')
        if ind['urls']:
            reasons.append('Có đường link lạ, không phải tên miền chính thức.')
    elif suspect_link:
        verdict, conf = ('scam', 0.8)
        reasons.append(f"Dẫn tới đường link lạ ({', '.join(ind['urls'])}) — không phải tên miền chính thức của {OFFICIAL}.")
        if OTP_ASK.search(t):
            reasons.append(f'Đòi nhập/cung cấp mã OTP — {OFFICIAL} không bao giờ hỏi OTP.')
    elif sig["scam_report"]:
        verdict, conf = ('scam', 0.75)
        reasons.append('Người gửi kể lại một vụ có người giả mạo/làm giả để đòi tiền, mã hoặc giấy tờ — đây là thủ đoạn lừa đảo.')
    elif len(sig["pretexts"]) >= 2 or ((money_ask - {"payment"}) and not sig["notice"]):
        verdict, conf = ('suspicious', 0.55)
        reasons.append('Có lời lẽ thường gặp trong tin lừa nhưng chưa thấy yêu cầu chuyển tiền rõ ràng — cần kiểm tra thêm.')
    elif sig["notice"]:
        verdict, conf = ('safe', 0.7)
        reasons.append('Giống thông báo giao dịch/hoá đơn đã hoàn tất, không đòi thêm tiền hay thông tin.')
    else:
        verdict, conf = ('safe', 0.4)
        reasons.append('Không thấy dấu hiệu yêu cầu chuyển tiền.')
    if is_victim:
        advice = ('Dừng gửi thêm tiền. Giữ biên lai và tin nhắn, liên hệ ngân hàng hoặc ví điện tử '
                  'qua kênh chính thức để báo sự việc và yêu cầu hỗ trợ tra soát giao dịch.')
    elif pay_to_withdraw:
        advice = 'Dừng nạp thêm. Nếu đã trả tiền, hãy giữ biên lai và liên hệ ngân hàng hoặc ví qua kênh chính thức.'
    elif verdict in {'scam', 'suspicious'}:
        advice = 'Không chuyển tiền. Thanh toán chỉ trong ứng dụng F1 Vay. Nếu đã chuyển, liên hệ ngân hàng để yêu cầu hỗ trợ tra soát.'
    else:
        advice = 'Nếu được yêu cầu thanh toán, hãy kiểm tra trong ứng dụng chính thức. Giữ bí mật mật khẩu, PIN và OTP.'
    mentions = receiver_mentions(text[:2000])
    leads = unresolved_receivers(mentions)
    keys = set()
    ind["accounts"], ind["phones"] = [], []
    for item in qualified_indicators(mentions):
        key = canonical_indicator(item)
        if key not in keys:
            group = "accounts" if item.kind == "bank_account" else "phones"
            ind[group].append(key.rsplit(":", 1)[1])
            keys.add(key)
    for url in ind["urls"]:
        if len(url) <= 250:
            keys.add(canonical_indicator(Indicator(kind="url", raw=url)))
    return {'verdict': verdict, 'confidence': conf, 'reporter_is_victim': is_victim, 'indicators': ind,
            'canonical_indicators': sorted(keys),
            'unresolved_receivers': [item.model_dump() for item in leads],
            'reasons': reasons, 'advice': advice, 'mode': MODE}
