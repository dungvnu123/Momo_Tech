import re

from app.ai.shield.indicators import canonical_indicator
from app.ai.shield.receivers import qualified_indicators, receiver_mentions, unresolved_receivers
from app.ai.shield.schemas import Indicator

from .constants import (HYPOTHETICAL_OR_THIRD_PARTY, INJECTION, LEGIT_HINT, MODE, NEGATED_PAYMENT,
                        OFFICIAL, OTP_ASK, PAY_TO_WITHDRAW, QUOTED_TEXT, SCAM_HINT, VICTIM_HINT)
from .indicators import extract_indicators, plain


def _reports_personal_loss(text):
    narrative = QUOTED_TEXT.sub(' ', text)
    return any(not HYPOTHETICAL_OR_THIRD_PARTY.search(narrative[:match.start()])
               for match in VICTIM_HINT.finditer(narrative))


def _requires_payment_to_withdraw(text):
    # Keep a denial and the next positive demand distinct. Decimal points in amounts stay in the clause.
    clauses = re.split(r'[!?;\n]|\.(?!\d)', text)
    return any(PAY_TO_WITHDRAW.search(NEGATED_PAYMENT.sub(' ', clause)) for clause in clauses)


def analyze_report(text: str, sender_verified: bool=False) -> dict:
    t = plain(text[:2000])
    ind = extract_indicators(t)
    reasons = []
    injection = INJECTION.search(t)
    if injection:
        reasons.append('Tin chứa câu tìm cách ra lệnh cho hệ thống kiểm duyệt — dấu hiệu lừa đảo, bị bỏ qua.')
    narrative = t.casefold()
    is_victim = _reports_personal_loss(narrative)
    pay_to_withdraw = _requires_payment_to_withdraw(narrative)
    scam_hint = SCAM_HINT.search(t)
    numeric_solicitation = (ind['accounts'] or ind['phones']) and scam_hint
    suspect_link = ind['urls'] and (scam_hint or OTP_ASK.search(t))
    if is_victim:
        reasons.append('Người gửi kể mình đã bị lừa hoặc mất tiền. Giao dịch cần được kiểm tra.')
    if pay_to_withdraw:
        reasons.append('Tin nhắn yêu cầu trả thêm tiền mới được rút vốn hoặc nhận lại tiền. Đây là dấu hiệu lừa đảo.')

    if is_victim or pay_to_withdraw:
        verdict, conf = ('scam', 0.85) if numeric_solicitation or suspect_link else ('suspicious', 0.8)
    elif sender_verified and (not (ind['accounts'] or ind['urls'])) and not injection:
        verdict, conf = ('safe', 0.95)
        reasons.append(f'Tin đến từ kênh chính thức đã xác thực của {OFFICIAL}, không chứa tài khoản hay đường link lạ.')
    elif LEGIT_HINT.search(t) and (not (ind['accounts'] or ind['phones'][1:])) and not injection:
        verdict, conf = ('safe', 0.8)
        reasons.append(f'Khớp mẫu tin chính thức của {OFFICIAL}: không yêu cầu chuyển khoản cá nhân.')
    elif numeric_solicitation:
        verdict, conf = ('scam', 0.85)
        reasons.append(f'Yêu cầu chuyển tiền vào tài khoản/ví cá nhân — {OFFICIAL} chỉ thu tiền trong ứng dụng.')
        if ind['urls']:
            reasons.append('Có đường link lạ, không phải tên miền chính thức.')
    elif suspect_link:
        verdict, conf = ('scam', 0.8)
        reasons.append(f"Dẫn tới đường link lạ ({', '.join(ind['urls'])}) — không phải tên miền chính thức của {OFFICIAL}.")
        if OTP_ASK.search(t):
            reasons.append(f'Đòi nhập/cung cấp mã OTP — {OFFICIAL} không bao giờ hỏi OTP.')
    elif scam_hint:
        verdict, conf = ('suspicious', 0.5)
        reasons.append('Có lời lẽ giục chuyển tiền nhưng chưa trích được tài khoản.')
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
