"""Offline regressions for unqualified receiver numbers. No model or network calls."""
import json
import unittest
from pathlib import Path

from app.ai.shield.indicators import validate_report
from app.ai.shield.schemas import Indicator, ReportAnalysis
from app.backend import mock_ai
from app.backend.knowledge.reports import report_view


CORPUS = Path(__file__).resolve().parents[1] / "eval/corpora/shield_frozen_20261202.json"


def analyze(text, *indicators, **extra):
    result = ReportAnalysis(verdict="scam", confidence=.8, reporter_is_victim=False,
                            reasons=["Example"], advice="Check the recipient",
                            indicators=indicators, **extra)
    validate_report(result, text)
    return report_view(result)


class ShieldReceiverTests(unittest.TestCase):
    def test_source_extraction_on_frozen_corpus_is_not_a_new_model_score(self):
        for row in json.loads(CORPUS.read_text(encoding="utf-8")):
            expected = [row["account"]] if row["account"] else []
            with self.subTest(case=row["case_id"]):
                for view in (analyze(row["text"]), mock_ai.analyze_report(row["text"])):
                    self.assertEqual([v["number"] for v in view["unresolved_receivers"]], expected)
                    self.assertFalse(set(expected) & set(view["indicators"]["phones"] + view["indicators"]["accounts"]))
                    self.assertEqual(view.get("canonical_indicators", []), [])

    def test_transfer_into_an_unqualified_number_is_a_lead_in_both_modes(self):
        for text in ("Tôi đã chuyển tiền vào số 123456789", "Chuyển khoản tới 123456789",
                     "Người nhận: 123456789", "Tôi chuyển 2 triệu đồng vào số 123456789",
                     "Chuyển tiền vào số: 123456789"):
            with self.subTest(text=text):
                for view in (analyze(text), mock_ai.analyze_report(text)):
                    self.assertEqual(view["unresolved_receivers"], [
                        {"kind": "receiver", "raw": "123456789", "number": "123456789"}])
                    self.assertEqual(view["indicators"]["accounts"], [])

    def test_display_keeps_leading_zeroes_and_exact_source_format(self):
        text = "Họ bảo tôi chuyển vào STK 0012-3456-78. Tổng đài 0901234567."
        view = analyze(text, Indicator(kind="phone", raw="0012-3456-78"),
                       Indicator(kind="phone", raw="0901234567"))
        self.assertEqual(view["unresolved_receivers"], [
            {"kind": "bank_account", "raw": "0012-3456-78", "number": "0012345678"}])
        self.assertEqual(view["canonical_indicators"], ["phone:0901234567"])

    def test_unrelated_bank_name_cannot_qualify_a_number(self):
        text = "Tôi gọi ACB. Sau đó họ yêu cầu chuyển vào số tài khoản 123456789."
        view = analyze(text, Indicator(kind="bank_account", raw="123456789", bank="ACB"))
        self.assertEqual(view["canonical_indicators"], [])
        self.assertEqual(view["unresolved_receivers"][0]["number"], "123456789")

    def test_scoped_and_unresolved_occurrences_of_same_digits_stay_distinct(self):
        text = "Tài khoản 123456789, ngân hàng MB Bank. Tin thứ hai ghi STK 123456789."
        view = analyze(text, Indicator(kind="bank_account", raw="123456789", bank="MBB"))
        self.assertEqual(view["canonical_indicators"], ["account:bank:MBB:123456789"])
        self.assertEqual(view["unresolved_receivers"][0]["number"], "123456789")
        known = analyze("STK 123456789, ngân hàng nhận: ACB.",
                        Indicator(kind="bank_account", raw="123456789", bank="ACB"))
        self.assertEqual(known["canonical_indicators"], ["account:bank:ACB:123456789"])
        self.assertEqual(known["unresolved_receivers"], [])
        for view in (analyze("STK 123456789, ngân hàng nhận: ACB."),
                     mock_ai.analyze_report("STK 123456789, ngân hàng nhận: ACB."),
                     analyze("STK 123456789 ngân hàng ACB.")):
            self.assertEqual(view["canonical_indicators"], ["account:bank:ACB:123456789"])
        self.assertEqual(analyze("STK 123456789 ngân hàng chưa rõ.")["unresolved_receivers"][0]["number"],
                         "123456789")

    def test_unrecognized_bank_is_scoped_only_when_explicit_and_not_a_placeholder(self):
        for name in ("chưa xác định", "không rõ", "Unknown"):
            text = "STK 123456789, ngân hàng " + name
            result = analyze(text, Indicator(kind="bank_account", raw="123456789", bank=name))
            self.assertEqual(result["canonical_indicators"], [])
            self.assertEqual(result["unresolved_receivers"][0]["number"], "123456789")
        result = analyze("STK 123456789, ngân hàng Sao Mai",
                         Indicator(kind="bank_account", raw="123456789", bank="Sao Mai"))
        self.assertEqual(result["canonical_indicators"], ["account:bank:SAO MAI:123456789"])
        self.assertEqual(result["unresolved_receivers"], [])

    def test_wallet_provider_and_phone_format_must_both_match(self):
        number = "0987654321"
        item = Indicator(kind="wallet", raw=number)
        known = analyze("Chuyển vào ví MoMo " + number, item)
        unknown = analyze("Chuyển vào ví Đom Đóm số " + number, item)
        self.assertEqual(known["canonical_indicators"], ["account:momo:" + number])
        self.assertEqual(unknown["canonical_indicators"], [])
        self.assertEqual(unknown["unresolved_receivers"][0]["kind"], "wallet")

    def test_otp_amount_contract_and_hotline_are_not_unresolved_receivers(self):
        text = ("OTP 123456, số hợp đồng 1234567890. Đã chuyển 12000000 đồng. "
                "Gọi hotline 0912345678. Tài khoản còn 18000000 đồng.")
        self.assertEqual(analyze(text)["unresolved_receivers"], [])
        with self.assertRaises(ValueError):
            analyze(text, unresolved_receivers=[{"raw": "123456", "number": "123456", "kind": "bank_account"}])

    def test_a_partial_or_invented_number_is_rejected(self):
        for raw in ("12345678", "876543210"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                analyze("Chuyển vào STK 123456789.", Indicator(kind="bank_account", raw=raw, bank="ACB"))


if __name__ == "__main__":
    unittest.main()


class ModelLeadMismatchTests(unittest.TestCase):
    """Model ghi lệch danh sách số chưa xác minh (sai loại/đoạn chữ) không được làm hỏng cả lượt — hệ thống tự tính lại."""

    def test_mismatched_model_leads_are_recomputed_not_rejected(self):
        text = "Tôi đã nạp 1,5 triệu vào ví Đom Đóm số 180620260018 theo lời nhóm bán vé. Tôi bị lừa rồi."
        from app.ai.shield.schemas import UnresolvedReceiver
        wrong = UnresolvedReceiver(kind="bank_account", raw="ví Đom Đóm số 180620260018", number="180620260018")
        view = analyze(text, unresolved_receivers=[wrong])
        self.assertEqual([v["number"] for v in view["unresolved_receivers"]], ["180620260018"])
        self.assertNotEqual(view["unresolved_receivers"][0]["raw"], wrong.raw)


class BankAliasAndHotlineTests(unittest.TestCase):
    """Hai ca AIOutputError đo ngày 03/12: mã Vietinbank khác (VTB/ICB) và tổng đài 1900 bị model ghi là số điện thoại."""

    def test_vietinbank_short_codes_match_the_named_bank(self):
        text = "Mua đơn mẫu 450k qua số tk 109 876 543 21 Vietinbank."
        for code in ("VTB", "ICB", "CTG"):
            with self.subTest(code=code):
                view = analyze(text, Indicator(kind="bank_account", raw="109 876 543 21 Vietinbank", bank=code))
                self.assertEqual(view["canonical_indicators"], ["account:bank:CTG:10987654321"])

    def test_service_hotline_marked_as_phone_is_dropped_not_fatal(self):
        text = "Nếu nhận được cuộc gọi yêu cầu chuyển tiền, hãy gọi tổng đài 1900 6868 để xác minh."
        view = analyze(text, Indicator(kind="phone", raw="1900 6868"))
        self.assertEqual(view["canonical_indicators"], [])

    def test_blank_bank_takes_the_bank_named_in_text_but_wrong_bank_is_rejected(self):
        text = "Mua đơn mẫu 450k qua số tk 109 876 543 21 Vietinbank."
        view = analyze(text, Indicator(kind="bank_account", raw="109 876 543 21 Vietinbank", bank=None))
        self.assertEqual(view["canonical_indicators"], ["account:bank:CTG:10987654321"])
        with self.assertRaises(ValueError):
            analyze(text, Indicator(kind="bank_account", raw="109 876 543 21 Vietinbank", bank="VCB"))

    def test_victim_report_marked_safe_is_raised_to_suspicious_not_rejected(self):
        result = ReportAnalysis(verdict="safe", confidence=.6, reporter_is_victim=True,
                                reasons=["Người gửi kể bị chiếm Facebook"], advice="Báo nền tảng")
        self.assertEqual(result.verdict, "suspicious")
