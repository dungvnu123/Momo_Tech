import unittest

from eval.score_ai import score


class AccountTakeoverRoleScoringTests(unittest.TestCase):
    def setUp(self):
        self.truth = {"fraud_rings": [
            {"type": "rented_wallet", "app_ids": ["F"]},
            {"type": "account_takeover_ekyc_bypass", "app_ids": ["A"]},
        ], "victims": [{"app_ids": ["V"]}]}
        self.row = {"alert_id": "case", "app_ids": ["F", "A", "V", "N"],
                    "status": "completed", "cluster_level": "suspicious",
                    "roles": {"F": "suspected_participant", "A": "possible_victim",
                              "V": "possible_victim", "N": "no_adverse_evidence"},
                    "baseline_mode": "rules", "rule_verdict": "fraud_ring",
                    "rule_members": ["F", "A"], "rule_victims": ["V"], "seconds": 1}

    def test_correct_takeover_owner_role_does_not_reduce_fraud_loan_detection(self):
        result = score([self.row], self.truth)
        roles = result["ai_individual_roles"]
        self.assertEqual((roles["fraud_found"], roles["fraud_in_scope"], roles["precision"]), (1, 1, 1))
        self.assertEqual((roles["victims_recognized"], roles["victims_in_scope"]), (2, 2))
        self.assertEqual((roles["fraud_as_victims"], roles["victims_as_offenders"]), (0, 0))
        apps = result["ai_fraudulent_applications"]
        self.assertEqual((apps["fraudulent_applications_found"], apps["fraudulent_applications_in_scope"]), (2, 2))
        self.assertEqual(apps["nonfraudulent_applications_flagged"], 2)
        self.assertEqual(result["ai_cluster_suspicion"]["fraud_as_victims"], 0)
        self.assertEqual(result["stored_rule_application_baseline"]["fraudulent_applications_found"], 2)
        self.assertEqual(result["stored_rule_baseline"]["victims_as_offenders"], 1)

    def test_accusing_takeover_owner_is_a_role_false_positive(self):
        row = {**self.row, "roles": {**self.row["roles"], "A": "suspected_participant"}}
        result = score([row], self.truth)["ai_individual_roles"]
        self.assertEqual((result["fraud_found"], result["fraud_in_scope"]), (1, 1))
        self.assertEqual(result["victims_as_offenders"], 1)
        self.assertEqual(result["precision"], .5)

    def test_explicit_victim_labels_override_fraud_application_membership(self):
        truth = {**self.truth, "victims": [{"app_ids": ["V", "F"]}]}
        row = {**self.row, "roles": {**self.row["roles"], "F": "possible_victim"}}
        roles = score([row], truth)["ai_individual_roles"]
        self.assertEqual((roles["fraud_in_scope"], roles["victims_recognized"], roles["fraud_as_victims"]), (0, 3, 0))

    def test_unscoped_takeover_owners_do_not_change_role_denominators(self):
        row = {**self.row, "app_ids": ["F", "V", "N"],
               "roles": {app: role for app, role in self.row["roles"].items() if app != "A"}}
        result = score([row], self.truth)
        self.assertEqual(result["ai_individual_roles"]["victims_in_scope"], 1)
        self.assertEqual(result["ai_fraudulent_applications"]["fraudulent_applications_in_scope"], 1)
