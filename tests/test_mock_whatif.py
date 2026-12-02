import asyncio
from copy import deepcopy
import unittest

from app.backend.mock_ai import explain_what_if


class RuleWhatIfTests(unittest.TestCase):
    def snapshot(self):
        return {"family": "ip", "label": "Dải IP", "app_ids": ["A", "B", "C", "D"],
                "before": {"decision": "investigate", "signals": ["ip_block", "device_hub"]},
                "after": {"decision": "investigate", "signals": ["device_hub"]},
                "groups_after": [{"app_ids": ["B", "C"], "links": ["Thiết bị"]}],
                "detached": ["A"], "questions": ["Ai sở hữu thiết bị?"]}

    def test_removed_ip_does_not_copy_original_roles_or_invent_evidence(self):
        base = {"version_id": "v-original", "application_assessments": [
            {"app_id": "A", "role": "suspected_participant"},
            {"app_id": "B", "role": "possible_victim"}]}
        result = asyncio.run(explain_what_if(self.snapshot(), base))
        rows = {row["app_id"]: row for row in result["application_comparisons"]}
        self.assertEqual(set(rows), {"A", "B", "C", "D"})
        self.assertEqual(rows["A"]["before_role"], "suspected_participant")
        self.assertEqual(rows["B"]["before_role"], "possible_victim")
        self.assertTrue(all(row["after_role"] == "undetermined" and not row["evidence"] for row in rows.values()))
        self.assertFalse(result["independent_evidence"])
        self.assertEqual((result["mode"], result["status"], result["base_version_id"]), ("rule", "completed", "v-original"))
        self.assertIn("tách", rows["A"]["reason"])
        self.assertIn("liên kết", rows["B"]["reason"])

    def test_no_evaluation_is_expressed_as_unknown_and_inputs_are_unchanged(self):
        snapshot = self.snapshot()
        base = {"application_assessments": [{"app_id": "A", "role": "possible_victim", "assessment_status": "not_assessed"}]}
        original = deepcopy((snapshot, base))
        result = asyncio.run(explain_what_if(snapshot, base))
        self.assertEqual(result["application_comparisons"][0]["before_role"], "undetermined")
        result["what_if"]["after"]["signals"].append("changed")
        self.assertEqual((snapshot, base), original)
        self.assertIn("Ai sở hữu thiết bị?", result["missing_information"])

    def test_ip_only_cluster_losing_basis_is_not_declared_benign(self):
        snapshot = self.snapshot()
        snapshot["after"] = {"decision": "skip", "signals": []}
        snapshot["groups_after"] = []
        snapshot["detached"] = ["A", "B", "C"]
        result = asyncio.run(explain_what_if(snapshot))
        self.assertIn("chưa đủ căn cứ", result["summary"])
        self.assertTrue(all(row["after_role"] == "undetermined" for row in result["application_comparisons"]))

    def test_comparison_scope_is_the_snapshot_not_extra_original_assessments(self):
        base = {"application_assessments": [{"app_id": "OUTSIDE", "role": "possible_victim"}]}
        result = asyncio.run(explain_what_if(self.snapshot(), base))
        self.assertEqual({row["app_id"] for row in result["application_comparisons"]}, {"A", "B", "C", "D"})


if __name__ == "__main__":
    unittest.main()
