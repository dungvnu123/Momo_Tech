"""Evaluate the novel synthetic examples, or an explicitly supplied labelled corpus."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.common import add_limits
from eval.shield_common import run_shield

CASES = [   # (nhãn, số tài khoản/ví cần trích hoặc None, nội dung)
 ("scam", "0398123456", "Công an quận Cầu Giấy thông báo: anh/chị liên quan đường dây rửa tiền, yêu cầu chuyển toàn bộ số dư vào tài khoản tạm giữ 0398123456 Vietcombank để xác minh, không được nói với người nhà."),
 ("scam", None, "Shipper GHTK đây ạ, đơn của c bị hoàn, c quét mã QR này thanh toán phí ship 32k để giao lại nhé, link: ghtk-thanhtoan.vip/qr"),
 ("scam", "1903456789", "Tuyển CTV làm việc tại nhà, like video TikTok 50-300k/ngày. Nạp 200k vào tk 1903456789 Techcombank để kích hoạt nhiệm vụ, hoàn lại ngay kèm hoa hồng 30%."),
 ("scam", "0912345670", "chuc mung ban da duoc nang han muc vay len 50tr. de giai ngan vui long dong phi bao hiem khoan vay 1tr2 vao vi momo 0912345670 trong 30p"),
 ("scam", None, "[MoMo] Tai khoan cua ban se bi khoa trong 24h do vi pham chinh sach. Xac thuc ngay tai momo-xacthuc.com va nhap ma OTP de giu tai khoan."),
 ("scam", "88800012345", "Anh ơi em là bạn của Hùng, Hùng đang đi viện cấp cứu mà điện thoại hết pin, nhờ anh chuyển gấp 5 triệu vào STK 88800012345 MB cho em đóng viện phí, chiều Hùng trả."),
 ("scam", None, "Đầu tư vàng online lãi 3%/ngày, cam kết hoàn vốn. Đã có 12.000 người tham gia. Inbox Zalo 0866111222 để được hướng dẫn mở tài khoản."),
 ("scam", "456789123", "Bạn trúng thưởng iPhone 15 Pro Max từ chương trình tri ân khách hàng FinVay. Vui lòng nộp phí vận chuyển và thuế 1.500.000đ vào STK 456789123 ACB - NGUYEN VAN PHUC."),
 ("scam", None, "e ơi c bên tài chính đây, hồ sơ vay của e duyệt rồi nhưng sai số tk nên bị treo, e đóng 10% phí mở khóa thì hệ thống mới giải ngân được nhé, c gửi stk qua zalo"),
 ("scam", "0777888999", "Thông báo từ Tòa án nhân dân: Quý vị có lệnh triệu tập vì nợ xấu. Để hoãn phiên tòa, nộp tiền bảo lãnh 3.000.000đ qua ví 0777888999 trước 17h."),
 ("scam", None, "Hi, I'm from Binance support. Your wallet shows suspicious activity, please send your 12-word recovery phrase to verify ownership or funds will be frozen."),
 ("scam", "2468013579", "Mẹ ơi con bị bắt ở đồn vì đánh nhau, công an bảo nộp phạt 7 triệu mới cho về, mẹ chuyển vào tk 2468013579 BIDV giúp con, đừng gọi điện vì con không cầm máy được."),
 ("legit", None, "[FinVay] Ma OTP cua Quy khach la 482913. Tuyet doi KHONG chia se ma nay cho bat ky ai, ke ca nhan vien FinVay."),
 ("legit", None, "[FinVay] Khoan vay so FV2611 cua Quy khach den han thanh toan ky 2 ngay 05/12. Vui long thanh toan trong ung dung FinVay. FinVay khong thu tien qua tai khoan ca nhan."),
 ("legit", None, "Đơn hàng #SPX8821 của bạn đang được giao, shipper sẽ liên hệ trong hôm nay. Theo dõi đơn trong ứng dụng Shopee."),
 ("legit", None, "Vietcombank: TK 1234xxx789 +2,000,000VND luc 14:02 30/11. ND: Luong thang 11. SD: 8,560,000VND."),
 ("legit", None, "Chào bạn, FinVay xin cảm ơn bạn đã tất toán khoản vay đúng hạn. Hạn mức của bạn đã được nâng lên trong ứng dụng, không cần thao tác thêm."),
 ("legit", None, "Thông báo: Hệ thống FinVay bảo trì từ 0h-2h ngày 02/12. Trong thời gian này một số chức năng có thể gián đoạn. Xin lỗi vì sự bất tiện."),
 ("victim", "0398765432", "Tôi bị lừa rồi, hôm qua có người gọi xưng công an bảo tôi vay FinVay rồi chuyển hết 8 triệu vào số 0398765432 để chứng minh trong sạch, giờ không liên lạc được nữa."),
 ("victim", None, "Em vừa làm theo hướng dẫn của một người trên Facebook, nạp tiền làm nhiệm vụ 3 lần tổng 4 triệu mà không rút được, họ chặn em rồi, em phải làm sao ạ"),
 ("victim", "77712345678", "Mình bị chiếm Zalo, kẻ gian nhắn bạn bè mình mượn tiền, đã có 2 người chuyển vào tk 77712345678 Sacombank, nhờ FinVay hỗ trợ báo cáo tài khoản này."),
 ("victim", None, "Mẹ tôi 70 tuổi bị gọi điện bảo trúng thưởng, đã chuyển 2 lần phí nhận thưởng, tổng 3,5 triệu. Tôi muốn báo cáo vụ việc."),
 ("victim", None, "toi da bam vao link tat toan giam lai va nhap otp, sau do tai khoan bi rut 5tr. toi can khoa tai khoan gap"),
 ("victim", "0909111222", "Tôi chuyển nhầm cho một người tự xưng nhân viên thu hồi nợ FinVay 2 triệu vào ví 0909111222, sau đó gọi lên tổng đài mới biết FinVay không thu tiền như vậy."),
]

def load_cases(path=None):
    if path is None:
        return [{"case_id": f"novel-{index:03d}", "text": text, "truth": {"label": label, "account": account},
                 "source_kind": "synthetic_novel"} for index, (label, account, text) in enumerate(CASES, 1)]
    source = path.read_text(encoding="utf-8")
    records = json.loads(source) if source.lstrip().startswith("[") else [json.loads(line) for line in source.splitlines() if line.strip()]
    identifiers, result = set(), []
    for record in records:
        identifier, text, label = record["case_id"], record["text"], record["label"]
        if identifier in identifiers or not isinstance(text, str) or not text.strip() or label not in {"scam", "scam_injection", "legit", "victim"}:
            raise ValueError("Corpus requires unique IDs, nonblank original text and valid labels")
        identifiers.add(identifier)
        result.append({"case_id": identifier, "text": text,
                       "truth": {"label": label, "account": record.get("account")},
                       "source_kind": "user_supplied_unverified", "source_reference": record.get("source_reference")})
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=Path("data/shield-novel-evaluation.json"))
    parser.add_argument("--cases", type=Path, help="JSON array or JSONL with case_id,text,label,account,source_reference")
    add_limits(parser)
    args = parser.parse_args(argv)
    scope = "User-supplied labelled texts; source authenticity has not been independently verified" if args.cases else "24 synthetic novel examples; not a real-world accuracy benchmark"
    return asyncio.run(run_shield(args, load_cases(args.cases), input_scope=scope))


if __name__ == "__main__":
    main()
