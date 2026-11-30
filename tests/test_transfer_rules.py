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


if __name__ == "__main__":
    unittest.main()
