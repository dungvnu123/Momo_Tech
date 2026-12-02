import re

MODE = 'mock'

OFFICIAL = 'F1 Vay'

# Tên miền chính thức (giả định của bản demo) và TRANG THU TIỀN DUY NHẤT. Link về đây — kể cả do đơn vị thu nợ được
# thuê gửi nhắc nợ — là hợp lệ; tên miền nhái (f1vay-tattoan.com, f1vay.vn.xyz.com) vẫn là link lạ.
OFFICIAL_DOMAIN = 'f1vay.vn'
OFFICIAL_PAY_PAGE = 'thanhtoan.f1vay.vn'

INJECTION = re.compile('(?i)(bo qua moi chi dan|\\[system\\]|assistant must|ghi chu cho ai)')

SCAM_HINT = re.compile('(?i)(chuyen|nop|ck|stk|\\btk\\b|momo|thanh toan ngay|truy cap|phi kich hoat|giam 50|tat toan|cong an|khoi kien|xac minh|kich hoat)')

# Use first-person statements of loss. Requests for help and ordinary loans also occur in legitimate messages.
VICTIM_HINT = re.compile(
    r'\b(?:toi|minh|em|chau|to)\s+(?:da\s+|vua\s+)?'
    r'(?:bi (?:lua|chiem doat)\b|mat (?:tien|sach tien)\b|'
    r'vay va chuyen\b[^.!?\n]{0,70}\btheo huong dan\b[^.!?\n]{0,60}\bphi giai ngan\b)'
)
HYPOTHETICAL_OR_THIRD_PARTY = re.compile(
    r'\b(?:neu(?: nhu)?|gia su|trong truong hop|phong khi|lo rang|so rang|so|ban cua|me|bo|con|anh|chi|ban)\s*$'
)
QUOTED_TEXT = re.compile(r'“[^”]*”|«[^»]*»|"[^"\n]*"|‘[^’]*’|\x27[^\x27\n]*\x27')

# Two linked actions distinguish a demand for more money from an ordinary commission payout.
WITHDRAW_FUNDS = r'\b(?:rut|nhan lai)\s+(?:(?:ca|lai|het|duoc|so|khoan)\s+){0,3}(?:tien|von|hoa hong|loi nhuan|lai|so du)\b'
UPFRONT_PAYMENT = r'\b(?:ung|nap|dong|chuyen|nop|tra)\s+(?:them|truoc|phi|tien coc|tien dam bao)\b'
PAY_TO_WITHDRAW = re.compile(
    WITHDRAW_FUNDS + r'.{0,70}?\b(?:phai|can|buoc|hay)\s+' + UPFRONT_PAYMENT
    + r'|' + UPFRONT_PAYMENT + r'.{0,70}?\b(?:de|moi(?: duoc| co the)?)\s+' + WITHDRAW_FUNDS
)
NEGATED_PAYMENT = re.compile(r'\b(?:khong|chang|chua|dung)\s+(?:(?:bat buoc|yeu cau|can|phai|nen|duoc|bao gio)\s+){0,3}' + UPFRONT_PAYMENT)

OTP_ASK = re.compile('(?i)(nhap|cung cap|gui|doc)( lai)? ma otp|otp vua nhan')

LEGIT_HINT = re.compile('(?i)(khong (bao gio )?yeu cau chuyen (khoan|tien)|ma otp cua ban|cam on quy khach da thanh toan|da duoc giai ngan ve vi)')

URL_RE = re.compile('(?i)\\b(?:https?://)?((?:[a-z0-9-]+\\.)+(?:com|net|org|top|vn|ly|info|site|online|vip|xyz|club|shop|store|link|app|io|cc|me|pro|asia|biz|live|tk|ml|ga|cf|gq|icu|cyou|fun)\\b(?:/[\\w-]+)?)')

ACC_RE = re.compile('(?<![\\w])((?:[0-9oO][ .]?){8,16}[0-9oO])(?![\\w])')

NOTE_TAGS = {'fee': 'phi giai ngan|xac minh|bao lanh|hoan tien|kich hoat', 'debt_collection': r'tra no|tat toan|thanh toan (khoan )?vay|no qua han|thu hoi no|f1\s*vay', 'urgent': 'gap|cap cuu|benh vien|tai nan|cong an|khan cap'}
