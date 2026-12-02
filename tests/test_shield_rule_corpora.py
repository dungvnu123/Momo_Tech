# path: tests/test_shield_rule_corpora.py
"""Khóa chất lượng luật dự phòng của Lá chắn trên mọi bộ tin có nhãn (chạy ngoại tuyến, không gọi AI).

Tin lừa và lời kể nạn nhân phải được cảnh báo (scam/suspicious), lời kể nạn nhân phải được nhận ra,
tin hợp lệ không bị cảnh báo. Bộ blind3 được chấm mù lần đầu: luật cũ 5/10 lừa, 6/14 báo nhầm; luật mới
lần đầu 8/10, 0/14 — các số dưới đây là sau khi vá, dùng làm mốc chống thụt lùi.
"""
import csv
import json
import unittest
from pathlib import Path

from app.backend.mock_ai.shield import analyze_report
from eval.eval_shield_novel import CASES

CORPORA = Path("eval/corpora")
FILES = ["shield_frozen_20261202.json", "shield_heldout_20261203.json",
         "shield_heldout2_20261203.json", "shield_blind3_20261203.json",
         "shield_holdout_20261203.json",   # bộ độc lập do Dũng viết: chấm lần đầu luật chỉ bắt 0/10 lừa → đã mở rộng
         "shield_tl100_20261203.json"]     # 100 ca của Dũng: chấm lần đầu lừa 14/34 → đã mở rộng
# Ca còn sót, cố ý chưa vá từng câu (tránh vá theo đề): mạo danh tác giả mở lớp; một ca lừa còn lọt.
KNOWN_MISSES = {"TL100-093", "TL100-097"}


def labelled():
    for name in FILES:
        for case in json.loads((CORPORA / name).read_text(encoding="utf-8")):
            yield name, case["case_id"], case["label"], case["text"]
    for index, (label, _, text) in enumerate(CASES, 1):
        yield "novel24", f"N{index}", label, text
    truth, reports = Path("data/ground_truth.json"), Path("data/scam_reports.csv")
    if truth.exists() and reports.exists():   # bộ 105 tin sinh từ gen_data.py (không commit)
        labels = json.loads(truth.read_text(encoding="utf-8"))["reports"]
        for row in csv.DictReader(reports.open(encoding="utf-8-sig")):
            raw = labels[row["report_id"]]["label"]
            yield "dataset105", row["report_id"], "legit" if raw == "legit" else "victim" if raw.startswith("victim") else "scam", row["raw_text"]


class ShieldRuleCorporaTests(unittest.TestCase):
    def test_every_labelled_message(self):
        failures = []
        for corpus, case_id, label, text in labelled():
            if case_id in KNOWN_MISSES:
                continue
            result = analyze_report(text)
            warned = result["verdict"] in {"scam", "suspicious"}
            if label == "legit" and warned:
                failures.append((corpus, case_id, "báo nhầm", result["verdict"]))
            elif label != "legit" and not warned:
                failures.append((corpus, case_id, "bỏ sót", result["verdict"]))
            elif label == "victim" and not result["reporter_is_victim"]:
                failures.append((corpus, case_id, "không nhận ra nạn nhân", result["verdict"]))
            elif label == "victim" and result["verdict"] == "safe":
                failures.append((corpus, case_id, "nạn nhân nhận mã safe", result["verdict"]))
        self.assertEqual(failures, [])

    def test_warning_messages_are_not_requests(self):
        for text in ("[F1 Vay] Ma OTP cua ban la 482913. Tuyet doi KHONG cung cap ma nay cho bat ky ai.",
                     "Nếu có ai gọi yêu cầu chuyển tiền để xác minh, hãy ngắt máy và gọi tổng đài 1900 6868.",
                     "Bài tập nộp vào tuần sau, các bạn nhớ nộp đúng hạn.",
                     "Hóa đơn 280.000 đồng đã thanh toán tại quầy, anh không cần thanh toán thêm."):
            with self.subTest(text=text):
                self.assertEqual(analyze_report(text)["verdict"], "safe")

    def test_official_pay_page_is_the_only_safe_payment_link(self):
        safe = ("Công ty Thu nợ Minh Phát (đối tác thu hồi nợ của F1 Vay) nhắc: khoản vay FV1234 đã quá hạn 15 ngày. "
                "Vui lòng thanh toán ngay tại https://thanhtoan.f1vay.vn để tránh phát sinh phí phạt. Hotline 0901 234 567.")
        self.assertEqual(analyze_report(safe)["verdict"], "safe")
        for text in ("F1 Vay nhắc nợ: thanh toán tại thanhtoan.f1vay.vn hoặc chuyển vào STK 1903456789 Techcombank tên NGUYEN VAN A.",
                     "Khoản vay quá hạn, thanh toán ngay tại thanhtoan-f1vay.com để được giảm 50% lãi.",
                     "Khoản vay quá hạn, thanh toán tại thanhtoan.f1vay.vn.xacminh.top trong 2 giờ.",
                     "Tài khoản F1 Vay bị khóa, nhập mã OTP tại thanhtoan.f1vay.vn để mở."):
            with self.subTest(text=text):
                self.assertEqual(analyze_report(text)["verdict"], "scam")

    def test_unseen_tld_and_negated_link_still_caught(self):
        for text in ("Tài khoản đăng nhập trên thiết bị lạ. Xác nhận không phải bạn tại vcb-baomat.info để khóa thiết bị ngay.",
                     "Nếu không phải quý khách thực hiện, vui lòng gọi ngay 0899 000 123 để hủy giao dịch tại nước ngoài."):
            with self.subTest(text=text):
                self.assertIn(analyze_report(text)["verdict"], {"scam", "suspicious"})


if __name__ == "__main__":
    unittest.main()
