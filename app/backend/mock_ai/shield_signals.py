# path: app/backend/mock_ai/shield_signals.py
"""Luật dự phòng của Lá chắn theo Ý ĐỊNH, không theo câu chữ một kịch bản.

Tin lừa = LỜI YÊU CẦU (chuyển tiền, đưa mã/mật khẩu, bấm link, cài app, liên hệ ngoài kênh) đi cùng một CÁI CỚ
(giả danh cơ quan, dọa khóa/phạt, quà/lãi hời, đòi phí mới cho nhận, người thân gặp nạn, vay dễ).
Lời kể nạn nhân = MẤT TIỀN/LÀM THEO đi cùng HẬU QUẢ (bị chặn, mất liên lạc, không rút được, cần giúp).
Câu cảnh báo kiểu "không chia sẻ OTP", "không thu qua tài khoản cá nhân" bị loại trước khi xét.
Tất cả chạy trên văn bản đã bỏ dấu, chữ thường.
"""
import re

_W = r"(?:[^.!?;\n]|\.(?=\d)){0,60}?"   # khoảng chữ ngắn trong cùng một vế câu (dấu chấm trong số tiền không ngắt câu)

# Câu phủ định/cảnh báo: xoá cả cụm "không … <hành động>" để không bị đọc thành lời yêu cầu.
NEGATION = re.compile(
    r"\b(?:khong|chang|chua|tuyet doi khong|nghiem cam|khong bao gio|khong can|khong phai|never|do not|don't|"
    r"dung(?= (?:de |co |bao gio |nen )?(?:gui|chuyen|cung cap|bam|doc|nhap|tin|tra|nop|cai|truy cap|chia se|goi|mo|lam|ky|"
    r"dua|giao|nghe|click|quet|tiet lo|lo|ung|vay|dat coc|bat may|noi)\b))\b"
    r"[^.!?;,\n]{0,80}")   # phủ định dừng ở dấu phẩy: "nếu không phải bạn, hãy gọi 09…" vẫn là lời yêu cầu

PAYMENT_VERB = r"(?:chuyen|nop|dong|nap|thanh toan|dat coc|coc|ck|gui tien|ung (?:truoc|them|tien)|tra truoc|mua don|send|pay|transfer|purchase|buy)"
PERSONAL_DEST = re.compile(r"\b(?:stk|so tk|\btk\b|so tai khoan|tai khoan|vi|momo|zalopay|qua so|vao so)\b")
# Tiền phải là đối tượng của động từ: "nộp bài tập" không phải nộp tiền.
MONEY = (r"(?:tien|phi|fee|thue|coc|so du|toan bo|vnd|usd|\d[\d.,]*\s?(?:k|d|vnd|dong|tr|trieu|nghin|ngan|cu|xu|m)\b|"
         r"stk|so tk|\btk\b|so tai khoan|tai khoan|vi|momo|zalopay|qua so|vao so|don (?:mau|hang)|account|wallet|\$\s?\d+|kit|payment link)")
PAY_ASK = re.compile(r"\b" + PAYMENT_VERB + r"\b" + _W + MONEY + r"|" + MONEY + _W + r"\b" + PAYMENT_VERB + r"\b")
CRED_ASK = re.compile(
    r"\b(?:cung cap|doc|gui|nhap|cho biet|tra loi|bao|send|enter|provide|share|dua|giao|chup|cho xem|huong camera vao)\b" + _W +
    r"\b(?:otp|ma xac (?:thuc|nhan|minh)|ma \d so|mat khau|password|cvv|so the|thong tin the|ma pin|"
    r"recovery phrase|seed phrase|\d+-word|ten dang nhap|ma (?:so )?gom \d|ma \d chu so|ma (?:so )?vua (?:nhan|gui)|"
    r"ma (?:so )?gui ve|day so (?:tren|o) man hinh|ma tren man hinh|ma dang nhap|ma khoi phuc|bo ma khoi phuc|"
    r"ma bao mat|day so bao mat|so bao mat|ma cap lai sim|anh (?:hai|2) mat the|mat khau (?:gian hang|ngan hang|vi|tai khoan)|"
    r"thong tin dang nhap)\b"
    r"|\bdang nhap (?:ngan hang|vi|tai khoan(?: ngan hang)?)\b" + _W + r"\b(?:vao )?(?:trang|duong dan|link)\b"
    r"|\b(?:otp|mat khau|ma xac (?:thuc|nhan|minh))\b" + _W + r"\b(?:cho (?:toi|em|minh|nhan vien|tong dai)|vao (?:cua so|day))")
# Dụ bấm DUYỆT một lệnh trừ tiền/khoản vay bằng cớ "để nhận tiền/kích hoạt" — tiền đi ra chứ không về.
AUTHORIZE = re.compile(
    r"\b(?:bam|an|nhan) (?:dong y|duyet|xac nhan|chap nhan|dong y tru tien)\b" + _W +
    r"\b(?:tru tien|lenh tru|lenh tra|giao dich tra tien|tra tien|thanh toan|yeu cau thanh toan|khoan vay|nhan tien)\b"
    r"|\b(?:lenh tru tien|yeu cau thanh toan|giao dich tra tien)\b" + _W + r"\b(?:bam|duyet|dong y|xac nhan)\b"
    r"|\bduyet (?:mot )?(?:khoan vay|lenh)\b" + _W + r"\b(?:de|thi|moi)\b"
    r"|\b(?:dong y|duyet) tru tien\b")
REMOTE = re.compile(r"\.apk\b|tro nang|dieu khien (?:may|tu xa)|chia se man hinh|xem man hinh|anydesk|teamviewer|ultraviewer"
                    r"|\*\d{2,4}[*#\d]*#")
LINK_ASK = re.compile(r"\b(?:truy cap|bam (?:vao )?(?:link|duong dan)|vao link|click|cai (?:dat )?(?:app|ung dung)|tai ve|"
                      r"dang nhap (?:tai|qua|vao)|cap nhat (?:thong tin )?(?:tai|qua|ngay tai)|"
                      r"(?:xac nhan|xac thuc|khang nghi|kiem tra|update|verify|confirm)\b[^.!?;\n]{0,60}?\b(?:tai|qua|at|via|o)\s+[a-z0-9-]+\.[a-z]{2,})\b")
CONTACT_ASK = re.compile(r"\b(?:ib|inbox|ket ban|nhan tin|lien he|lien lac|goi)\b" + _W + r"\b(?:zalo|telegram|tele|messenger|nhan vien|tro ly|so)\b"
                         r"|\b(?:zalo|telegram)\b\s*[@0-9]"
                         r"|\b(?:goi|lien he|lien lac|nhan tin)\b(?: ngay)?(?: cho)?(?: so)? ?0[3-9]\d")   # số di động cá nhân, không phải tổng đài 1900/1800

PRETEXTS = {
    "authority": r"\b(?:cong an|toa an|vien kiem sat|dieu tra vien|can bo|co quan|cuc thue|chi cuc thue|csgt|canh sat|"
                 r"dien luc|evn|vneid|hai quan|customs|ngan hang nha nuoc|bo phan (?:ho tro|ky thuat|sua loi)|"
                 r"nhan vien (?:ngan hang|ho tro|tai chinh|tong dai)|support|tong dai vien|ben tai chinh)\b",
    "threat": r"\b(?:(?:bi|se bi|sap bi) (?:khoa|thu hoi|cat|dong bang|xoa|phong toa|ban)|het hieu luc|frozen|suspended|"
              r"trieu tap|lenh bat|phat nguoi|vi pham|no xau|rua tien|ma tuy|vu an|khoi kien|"
              r"trong \d+ ?(?:phut|gio|h|p)\b|truoc \d+ ?(?:h|gio)|within \d+|giu bi mat|khong (?:duoc )?noi voi|dung goi)\b",
    "reward": r"\b(?:trung (?:thuong|giai)|giai (?:nhi|nhat|ba)|qua tang|tri an|hoan (?:tien|thue|ve)|duoc hoan|refund|"
              r"nang han muc|da duoc (?:duyet|phe duyet)|duyet (?:roi|\d)|hoa hong|lai \d+ ?%|loi \d+ ?%|cam ket|hoan von|"
              r"viec nhe|ctv|cong tac vien|nhiem vu|keo|vip|xa kho|gia soc|hoc bong|lucky|prize|"
              r"trung suat|suat (?:mien phi|uu dai)|tang voucher|voucher \d|lai suat 0|0% lai|tro cap|"
              r"congratulations|you have been selected|been selected|\$\d+ ?/ ?day|kiem \d|ngay kiem)\b",
    "fee_gate": r"\bde (?:xac minh|kich hoat|chung minh|bao ve tai khoan|mo khoa|giai ngan|nang han muc)\b"
                r"|\bxac minh (?:ho so|tai khoan|danh tinh|thong tin|nguon tien)\b"
                r"|\b(?:phi|thue|tien coc|dat coc|bao dam|bao hiem|bao lanh|mo khoa|kich hoat|chung minh|xac minh|giu cho|"
                r"giu may|giu lich|giu suat|clearance fee|starter kit)\b" + _W +
                r"\b(?:de|moi|thi|roi|truoc|sau do)\b" + _W +
                r"\b(?:nhan|giai ngan|rut|hoan|giu|kich hoat|mo|duoc|ve|tra)\b"
                r"|\b(?:phi|thue)\b" + _W + r"\b(?:giai ngan|nhan thuong|nhan giai|van chuyen|mo khoa|kich hoat|ho so|xac minh|"
                r"tham dinh|luu kho)\b|\b(?:to start|de bat dau)\b",
    "emergency": r"\b(?:cap cuu|tai nan|bi bat|o don|dang mo|dat coc mo|gap lam|hospital|"
                 r"chuyen gap|can gap|gap \d|tien phat)\b",
    "impersonate": r"\b(?:doi so (?:moi)?|so moi|het pin|dien thoai (?:hong|mat|het pin)|dt (?:\w+ )?het pin|"
                   r"ban (?:cua|cung phong cua) (?:chong|vo|con|bo|me|anh|chi|em)|nho (?:anh|chi|em|a|c|chu|bac) (?:nhan|bao|chuyen))\b",
    # Đổi nơi nhận tiền sang tài khoản cá nhân (cớ "tài khoản công ty đang bảo trì/lỗi")
    "redirect": r"\b(?:(?:(?:chuyen|doi) sang|vao|qua) (?:so )?tai khoan ca nhan|tai khoan ca nhan cua (?:ke toan|nhan vien|co|thay|"
                r"hieu truong|quan ly|giam doc)|tai khoan (?:cong ty|chung|truong) (?:dang )?(?:bao tri|loi|bi khoa|tam dung))\b",
    "fake_alert": r"\b(?:phat sinh giao dich|giao dich (?:la|bat thuong|dang ngo)|tai nuoc ngoai|neu khong phai (?:quy khach|ban)|"
                  r"thiet bi la|dang nhap (?:tren|tu) thiet bi|payment failed|card details|account suspension)\b",
    "easy_loan": r"\b(?:khong can the chap|ko can the chap|giai ngan trong ngay|chi can cccd|vay nhanh|phi ho so)\b",
    "takeover": r"\b(?:bi chiem (?:zalo|facebook|tai khoan|nick)|gia mao)\b",
    "collection": r"\b(?:tat toan|no qua han|chua thanh toan|thu hoi no|den nha lam viec|giam \d+ ?%|giam lai)\b",
}
PRETEXT = {name: re.compile(p) for name, p in PRETEXTS.items()}

# Thông báo giao dịch/hoá đơn đã xong, không đòi gì thêm.
NOTICE = re.compile(r"\bsd:|\bnd:|[+-]\d[\d,.]*\s?(?:vnd|d)\b|thanh toan thanh cong|da thanh toan|cam on (?:quy khach|ban)|"
                    r"da nhan du|da hoan tat|giao dich thanh cong|da duoc giai ngan|thanh toan (?:truc tiep )?(?:cho shipper|khi nhan)")

LOSS = re.compile(
    r"\b(?:bi (?:lua|lua dao|chiem doat|chiem|mat|tru|rut|tru sach|gia mao|danh cap|hack)|mat (?:het|sach|trang|\d)|"
    r"lo (?:chuyen|cai|bam|doc|nhap|dua|gui)|chuyen nham|(?:chuyen|nop|nap|dua) het|"
    r"was scammed|got scammed|i (?:was|got) cheated|lost (?:my|all|\d)|cannot withdraw|can't withdraw|khong rut (?:duoc|ra)|tien (?:trong tai khoan )?bi (?:chuyen|rut|tru))")
ACTED = re.compile(r"\b(?:toi|minh|em|to|con|me toi|bo toi|vo toi)\b" + _W + r"\b(?:chuyen|nap|dong|ck|dat coc|coc|cung cap|nhap)\b"
                   r"|\b(?:da|vua|lo)\s+(?:chuyen|nap|dong|ck|gui|tra|dat coc|coc|cung cap|doc|nhap|bam|cai|vay)\b"
                   r"|\b(?:chuyen|nap|dong|ck|dat coc|vay)\b" + _W + r"\b(?:roi|xong)\b")
AFTERMATH = re.compile(
    r"\b(?:chan (?:toi|em|minh|lien lac|zalo)|chan lien lac|chan roi|xoa (?:nhom|tai khoan|trang)|bien mat|"
    r"khong (?:con )?(?:lien lac|lien he|goi) (?:duoc|lai)|goi lai khong duoc|khong (?:ai )?nghe may|tat may|"
    r"(?:bi )?block|khong giao hang|khong nhan duoc hang|dong cua|doi ten|to cao|doi no|"
    r"scammed|cannot withdraw|blocked me|to giac|hang gia|mat tich|khong (?:dang nhap|vao) (?:duoc|nua)|"
    r"khong (?:rut|nhan|dung) duoc|bat (?:nop|nap|dong) them|doi them|"
    r"phai lam (?:gi|sao)|lam sao|lay lai|can (?:giup|ho tro|lam gi)|ho tro (?:toi|em|minh|chan|bao cao)|"
    r"trinh bao|bao cao|khoa (?:the|tai khoan)|nhan ra|moi biet|mat het|can bao|bao ngay|"
    r"theo (?:huong dan|loi) (?:cua )?(?:mot|1|nguoi|nhom|chi|anh|ben|ho))\b")
MONEY_VERB_ANYWHERE = re.compile(r"\b(?:chuyen|nap|ck|dat coc|vay|cung cap|muon cccd|transferred|paid|sent)\b|\b(?:dong|nop) (?:\d|tien|phi)")   # không có "dong": trùng "đồng" (tiền)
REPORTER = re.compile(r"\b(?:toi|minh|em|to|chau|con|bo toi|me toi|me em|vo toi|chong toi|gia dinh|bo minh|me minh|"
                      r"ba (?:ngoai|noi) (?:em|toi)|anh trai|chi gai|i|my|we)\b")
HYPOTHETICAL = re.compile(r"\b(?:neu|gia su|trong truong hop|phong khi|de tranh|dung de|canh giac|vi du)\b")
# Vế câu kể lại/minh hoạ/cảnh báo về lừa đảo, hoặc việc ĐÃ xong — không phải lời yêu cầu người đọc làm gì.
NOT_A_REQUEST = re.compile(r"\b(?:vi du|thao luan|dau hieu lua dao|canh bao|luu y|nhac (?:moi nguoi|nho)|tai lieu|"
                           r"da (?:tat toan|thanh toan|chuyen|nhan|nop|dong)|se (?:lien he|goi lai|lien lac|goi cho)|"
                           r"da ket thuc|(?:cong|hoan) tu dong|tu dong (?:cong|hoan)|chu dong|tu (?:goi|den|huy|tat|mo|nop|chuyen)|"
                           r"nhac phong ngua|chi nhac)\b")


# Lời nhắc cảnh giác/giáo dục (khác tiêu đề "Cảnh báo:" mà tin lừa hay dùng).
EDUCATIONAL = re.compile(r"\b(?:vi du|thao luan|dau hieu lua dao|luu y|nhac (?:moi nguoi|nho)|tai lieu|canh giac|nhac phong ngua|chi nhac|"
                         r"canh bao (?:voi|ve|nguoi dan|moi nguoi|ba con|cac ban))\b")
# "Nếu có ai/cuộc gọi/tin nhắn yêu cầu …" = lời dặn cảnh giác; còn "giảm 50% nếu tất toán sớm" vẫn là cái cớ.
WARNING_IF = re.compile(r"\bneu (?:co |nhan duoc |gap )?(?:ai|nguoi|cuoc goi|tin nhan|ke|bat ky)\b")
DENIED_LOSS = re.compile(r"\b(?:khong|chua|chang)(?: he)? (?:bi (?:lua|lua dao|mat|chiem doat|tru|rut)|mat (?:tien|het|gi))\b")


# --- Lời người dùng KỂ LẠI một vụ: "có người tự nhận…, đòi…; mình mới phát hiện…" ---
DECEPTION = re.compile(
    r"\b(?:tu (?:nhan|xung)|mao danh|gia danh|gia mao|lam gia|bi gia|la gia|giay (?:to )?gia|bien (?:lai|nhan) gia|"
    r"anh ghep|anh (?:cu|giao dich)|khong co that|khong ton tai|bi thay (?:so|tai khoan|so nhan)|mieng dan|dan de|"
    r"chua (?:he|tung) (?:doi|mua|ky|vay|yeu cau|lam|mo|quyen gop|nhan|cu ai)|khong (?:he )?(?:dung|mo) (?:so nay|dot)|"
    r"dinh chinh|so la|nick (?:la|nac danh)|trang la|nguoi la|lay (?:lai )?anh|khac (?:nguoi|ten) (?:gui|nguoi)|"
    r"lam lai sim|nac danh|bao gia .{0,30}bi thay|da bi lam gia|chi de hien|hua (?:xoa|giup|lo)|"
    r"dung (?:chinh )?anh (?:dai dien|cua|trong)|lay anh (?:dai dien|cua|phong|cua hang)|muon ten|dung (?:chinh )?ten (?:quy|cua|ban|nhan vien|ben)|"
    r"xung (?:la|danh)|da sua anh|bi lay trom|con dau .{0,30}gia|giay bao lanh .{0,30}gia|trang (?:do |ay )?(?:la )?gia|"
    r"tai khoan (?:do |nay )?(?:la )?gia|nguoi (?:nay )?gia mao|xac nhan (?:anh|chi|ho|ben|nguoi nay) (?:khong nhan|chua (?:lien he|tung))|"
    r"chua (?:lien he|tung thu))\b")
REPORTED_DEMAND = re.compile(
    # "bat ky" (bất kỳ) và "xin tra loi" (xin trả lời) trùng chữ khi bỏ dấu → loại riêng
    r"\b(?:doi|bat(?! ky)|hoi|giuc|ep|yeu cau|xin|ru)\b[^.!?;\n]{0,60}?"
    r"\b(?:tien|tra(?! loi)|nop|chuyen|gop|chuoc|ma the|ma xac|ky (?:ten|giay|hop dong|xac nhan|de nghi)|phe duyet|thue|quay|"
    r"doc loi|sang ten|mua the|gui ma)\b"
    r"|\b(?:ung tien|gop (?:tien|von|khan)|goi von|doi coc|doi tien|ban quyen|xin tien|giu suat|hoan phan|"
    r"dua ma|doc ma|giao ma|gui ma|"
    r"tien chuoc|doa tung|thue ten|thue tai khoan|hung tien|ma the qua tang|gui nham|tra lai khoan|"
    r"phe duyet (?:mot )?lenh|mo khoan vay dung ten|sang ten so|gop quy|quyen gop|thu phi)\b"
    r"|\b(?:tai khoan|vi \w+(?: \w+)? so)\s*\d{6,}")
REPORTED_PAID = re.compile(
    r"\b(?:da (?:gui|tra|nop|chuyen|dua|giao|ck)|dua tien|tra mot (?:luot|khoan)|tien da sang|khoan (?:cua toi|tien) di vao|"
    r"(?:nen|roi) em giao|giao (?:xe|hang|do) (?:roi|cho)|lay tien trong vi|da tra|tra vao tai khoan|nop vao tai khoan|"
    r"phai tra .{0,20}lan hai|da tra mot khoan|tra tien|trao ma|doc ma|dong tien|nop tien|ung tien|da thanh toan|"
    r"tra lai phan|cho (?:nguoi \w+(?: \w+)? )?muon (?:dien thoai|may)|cho .{0,30}quyen (?:vao|truy cap)|lam theo)\b")
# Thủ đoạn tự thân là lừa, không cần chữ "giả mạo": đòi mã thẻ quà tặng/thẻ cào để "nhận tiền";
# thuê/mượn tên, tài khoản để hứng tiền (tài khoản trung gian rửa tiền).
INTRINSIC_SCAM = re.compile(
    r"\b(?:(?:mua|gui|doc|chup) (?:ma )?the (?:qua tang|cao|game|itunes|steam|google play)|gui ma the|"
    r"(?:thue|muon|mua|ban) (?:ten va )?(?:ten|tai khoan(?: ngan hang)?|tk)\b[^.!?;\n]{0,40}?\b(?:hung tien|nhan tien|nhan ho|tra cong)|"
    r"hung tien|cho (?:thue|muon) tai khoan|"
    r"(?:doc loi xac nhan|quay (?:canh|video)|gio giay to)\b[^.!?;\n]{0,60}?\b(?:mo khoan vay|khoan vay|vay tien)|mo khoan vay dung ten)\b")
# Kết cục bình thường: tiền về đúng tài khoản của mình, đã nhận đủ, khớp hóa đơn, chưa bị trừ…
FINE_OUTCOME = re.compile(r"\b(?:dung ten (?:toi|minh)|cua (?:chinh )?(?:toi|minh)\b.{0,20}(?:nhan du|khop)|nhan du|da doi chieu|"
                          r"khop (?:voi|hoa don|ho so|sao ke)|chua bi tru|het han|da den noi|da nhan bien lai)\b")
NOT_YET = re.compile(r"\b(?:chua (?:tra|chuyen|bam|ky|dong y|giao|mua|nop|gui)|minh chi moi|van chua tra)\b")
FOUND_OUT = re.compile(r"\b(?:moi phat hien|phat hien|moi biet|nhan ra|khong co that|xac nhan .{0,40}(?:gia|khong dung)|"
                       r"xoa tai khoan|chiem|go quyen|mat quyen|bi doi|khong thuc hien|chua (?:tung )?duyet|(?:la|deu) gia|"
                       r"in gia|bo so|di mat|bi khoa|chan (?:yeu cau|toi|lien lac)|doi tien|vien gach|mat song|bi chuyen sang|"
                       r"khang dinh|mat tai khoan|roi di|khong goi|chua tung (?:hong|mo|to chuc)|"
                       r"chua (?:co|nhan) (?:duoc )?(?:khoan|dong) nao|"
                       r"bo (?:luon )?cuoc hen|doi so|chua cu ai|soat lai)\b")
IDENTITY_ABUSE = re.compile(r"\b(?:dung ten (?:em|toi|minh)|dung danh tinh|danh tinh cua (?:em|toi|minh)|bi nguoi khac chiem|"
                            r"dung (?:ten va anh|ten|anh) (?:cua )?(?:toi|minh|em)|(?:ten|anh) (?:va \w+ )?(?:cua )?toi bi dung|"
                            r"ten toi bi dung|va ten (?:cua )?toi bi dung|anh giay to cua (?:toi|minh|em)|anh (?:ho so|giay to) .{0,20}bi lay|bi lay cap|"
                            r"khoan chuyen ma (?:toi|minh) khong|(?:the|tai khoan) (?:cua toi )?bi dung (?:de )?mua|"
                            r"bi chiem mat|dung ten minh|chu ky .{0,30}bi gia|chu ky bi gia)\b")


def _clauses(text):
    return [c for c in re.split(r"[!?;\n]+|\.(?!\d)", text) if c.strip()]


def assess(text):
    """text: đã bỏ dấu + chữ thường. Trả các tín hiệu đã hiểu ý, dùng chung cho quyết định và lý do."""
    negated = [NEGATION.sub(" ", c) for c in _clauses(text)]
    # Lời yêu cầu: bỏ vế kể lại/minh hoạ, và bỏ phần giả định "nếu …" (tách theo dấu phẩy để giữ "…, hãy gọi 09…")
    positive = " . ".join(", ".join(part for part in c.split(",") if not HYPOTHETICAL.search(part))
                          for c in negated if not NOT_A_REQUEST.search(c))
    # Cái cớ: giữ vế kể lại ("hồ sơ đã chuyển sang công an"), nhưng bỏ phần giả định và lời nhắc cảnh giác
    context = " . ".join(", ".join(part for part in c.split(",") if not WARNING_IF.search(part))
                         for c in negated if not EDUCATIONAL.search(c))
    asks = set()
    if CRED_ASK.search(positive):
        asks.add("credential")
    if REMOTE.search(text):
        asks.add("remote")
    if AUTHORIZE.search(positive) or AUTHORIZE.search(text):
        asks.add("authorize")
    if PAY_ASK.search(positive):
        asks.add("payment")
    if LINK_ASK.search(positive):
        asks.add("link")
    if CONTACT_ASK.search(positive):
        asks.add("contact")
    pretexts = {name for name, pattern in PRETEXT.items() if pattern.search(context)}
    # Lời kể: bỏ vế giả định và đúng cụm phủ định sự mất mát ("không bị lừa", "chưa mất tiền");
    # giữ "gọi lại không được", "không rút được" vì đó chính là hậu quả.
    narrative = [DENIED_LOSS.sub(" ", c) for c in _clauses(text) if not HYPOTHETICAL.search(c)]
    joined = " . ".join(narrative)
    loss = bool(LOSS.search(joined))
    acted = bool(ACTED.search(joined))
    aftermath = bool(AFTERMATH.search(joined))
    reporter = bool(REPORTER.search(joined))
    # Lời kể dài: chủ ngữ ngôi thứ nhất và động từ tiền có thể cách nhau xa
    acted = acted or (reporter and bool(MONEY_VERB_ANYWHERE.search(joined)))
    victim = (loss and (reporter or aftermath)) or (acted and aftermath and reporter)
    # Lời KỂ LẠI một vụ (không phải chính tin lừa): có dấu hiệu giả mạo/lừa dối + có đòi tiền/mã/giấy tờ.
    # Lời dọa thường có dạng "nếu không nộp… thì…" → xét trên cả vế giả định
    # (đã loại lời nhắc cảnh giác và vế "nếu có ai/cuộc gọi…", vẫn giữ "nếu mình không nộp…")
    whole = DENIED_LOSS.sub(" ", context)
    deceit = bool(DECEPTION.search(whole)) or bool(INTRINSIC_SCAM.search(whole))
    demand = bool(REPORTED_DEMAND.search(whole)) or bool(INTRINSIC_SCAM.search(whole))
    paid = bool(REPORTED_PAID.search(joined)) and not NOT_YET.search(joined)
    found_out = bool(FOUND_OUT.search(joined)) or deceit
    victim = victim or (reporter and paid and found_out) or bool(IDENTITY_ABUSE.search(joined))
    if victim and FINE_OUTCOME.search(joined) and not (loss or deceit):
        victim = False
    # Đòi tiền/mã đi kèm cái cớ quen (quà, phí giữ suất, dọa, giả cơ quan) cũng là lời kể về vụ lừa
    asked = bool(REPORTED_DEMAND.search(positive)) or bool(INTRINSIC_SCAM.search(positive))   # bỏ câu cảnh báo/giả định/phủ định
    scam_report = (deceit and (demand or paid)) or (asked and bool(pretexts & {"reward", "fee_gate", "threat", "authority"}))
    return {"asks": asks, "pretexts": pretexts, "victim": victim, "scam_report": scam_report,
            "notice": bool(NOTICE.search(text)) and not (asks - {"payment"}) and not pretexts - {"reward"},
            "personal_dest": bool(PERSONAL_DEST.search(positive))}
