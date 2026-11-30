# path: tests/test_transfer_rules.py
import unittest

from app.backend import mock_ai as ai

BASE = dict(amount=9_000_000, loan_amount=10_000_000, minutes_after_disbursal=20, to_name_matches_borrower=False,
            recipient_in_contacts=False, contact_saved_minutes_ago=None, prior_transfers_to_recipient=0,
            simo_flag=False, to_wallet_age_days=None, note="", times_reported=0)


class TransferRuleTests(unittest.TestCase):
    def test_simo_on_familiar_recipient_warns_but_stranger_is_high_risk(self):
        familiar = {**BASE, "minutes_after_disbursal": 5000, "simo_flag": True, "recipient_in_contacts": True,
                    "contact_saved_minutes_ago": 99999, "prior_transfers_to_recipient": 7}
        self.assertEqual(ai.check_transfer(familiar)["decision"], "warn")
        self.assertEqual(ai.check_transfer({**BASE, "minutes_after_disbursal": 5000, "simo_flag": True})["decision"], "hold")

    def test_scenario_checks_match_the_scam_script(self):
        self.assertIn("Công an", ai.scenario_checks({**BASE, "note": "cong an yeu cau chuyen"})[0])
        self.assertIn("phí giải ngân", ai.scenario_checks({**BASE, "note": "phi giai ngan"})[0])
        self.assertIn("vay rồi chuyển", ai.scenario_checks(BASE)[0])
        self.assertEqual(ai.scenario_checks({**BASE, "amount": 100_000}), [])

    def test_lending_brand_in_note_still_flags_private_debt_collection(self):
        context = {**BASE, "amount": 100_000, "minutes_after_disbursal": 5000}
        self.assertEqual(ai.check_transfer(context)["decision"], "allow")
        for brand in ("F1 Vay", "F1 VAY", "F1Vay", "f1 vay", "f1vay"):
            with self.subTest(brand=brand):
                self.assertIn("debt_collection", ai.note_tags(brand))
                result = ai.check_transfer({**context, "note": brand})
                self.assertEqual(result["decision"], "hold")
                self.assertIn("F1 Vay chỉ thu nợ trong ứng dụng", result["message_for_customer"])

    def test_official_f1vay_message_and_brand_impersonation_remain_distinct(self):
        official = ai.analyze_report(
            "[F1 Vay] Ma OTP cua ban la 482913. Tuyet doi KHONG cung cap ma nay cho bat ky ai.",
            sender_verified=True,
        )
        self.assertEqual(official["verdict"], "safe")
        self.assertIn("F1 Vay", " ".join(official["reasons"]))
        impersonation = ai.analyze_report(
            "[F1 Vay] Chuyen phi giai ngan 500000d vao STK 1903456789 de kich hoat khoan vay."
        )
        self.assertEqual(impersonation["verdict"], "scam")
        self.assertIn("F1 Vay", impersonation["advice"])

    def test_spaced_display_brand_keeps_compact_domain_matching(self):
        self.assertEqual(ai.extract_indicators("https://f1vay.vn https://F1VAY.vn")["urls"], [])
        self.assertEqual(ai.extract_indicators("https://f1vay-tattoan.com")["urls"], ["f1vay-tattoan.com"])
        result = ai.analyze_report("[F1 Vay] Truy cap f1vay-tattoan.com va nhap ma OTP vua nhan")
        self.assertEqual(result["verdict"], "scam")


if __name__ == "__main__":
    unittest.main()
