import json
import unittest

from app.backend.evidence.rule_leads import rule_leads


class RuleLeadTests(unittest.TestCase):
    def test_protected_borrower_is_context_not_a_rule_target(self):
        profiles = [{"app_id": app_id, "record_id": "technical_snapshot:" + app_id,
                     "adverse_signals": ["vpn", "new_sim", "emulator"]} for app_id in "ABV"]
        transfers = [{"app_id": app_id, "record_id": "transfers:" + app_id,
                      "recipient_node_id": "recipient_opaque", "status": "done"} for app_id in "ABV"]
        victims = {app_id: {"possible_victim_signal": app_id == "V"} for app_id in "ABV"}
        result = rule_leads([], transfers, profiles, victims)
        self.assertEqual(result["total"], 2)
        for lead in result["items"]:
            self.assertEqual(lead["app_ids"], ["A", "B"])
            self.assertNotIn("role", lead)
        flow = result["items"][1]
        self.assertEqual(flow["suggested_reads"][0]["arguments"]["node_id"], "recipient_opaque")
        self.assertIn("nạn nhân", flow["innocent_alternative"])

    def test_graph_leads_keep_source_attribution_and_hide_identifiers(self):
        apps = [{"app_id": app_id, "device_id": "PRIVATE_DEVICE", "ref1_phone": "0909998887",
                 "ref2_phone": "0909998887"} for app_id in "AB"]
        victims = {app_id: {"possible_victim_signal": False} for app_id in "AB"}
        result = rule_leads(apps, [], [], victims)
        self.assertEqual(result["total"], 2)
        for lead in result["items"]:
            self.assertEqual(lead["source_record_ids"], ["technical_snapshot:A", "technical_snapshot:B"])
            self.assertEqual(lead["suggested_reads"][0]["tool"], "related_applications")
        encoded = json.dumps(result)
        self.assertNotIn("PRIVATE_DEVICE", encoded)
        self.assertNotIn("0909998887", encoded)

    def test_held_transfers_and_all_protected_groups_do_not_create_leads(self):
        victims = {app_id: {"possible_victim_signal": True} for app_id in "ABC"}
        transfers = [{"app_id": app_id, "record_id": "transfers:" + app_id,
                      "recipient_node_id": "node", "status": "held"} for app_id in "ABC"]
        self.assertEqual(rule_leads([], transfers, [], victims)["items"], [])
        apps = [{"app_id": app_id, "device_id": "  ", "ref1_phone": "  "} for app_id in "ABC"]
        unprotected = {app_id: {"possible_victim_signal": False} for app_id in "ABC"}
        self.assertEqual(rule_leads(apps, [], [], unprotected)["items"], [])

    def test_large_cohort_has_bounded_leads_and_explicit_coverage(self):
        apps = [{"app_id": str(index), "device_id": "shared", "ref1_phone": str(index // 2)}
                for index in range(30)]
        victims = {app["app_id"]: {"possible_victim_signal": False} for app in apps}
        result = rule_leads(apps, [], [], victims)
        self.assertEqual(len(result["items"]), 6)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["total"], 16)
        self.assertEqual(len(result["items"][0]["app_ids"]), 8)
        self.assertTrue(result["items"][0]["app_ids_truncated"])
        self.assertTrue(result["items"][0]["source_record_ids_truncated"])

    def test_lead_selection_is_stable_when_recipient_aliases_change(self):
        victims = {str(index): {"possible_victim_signal": False} for index in range(21)}
        def selected(reverse):
            rows = [{"app_id": str(index), "record_id": "transfers:" + str(index).zfill(2),
                     "recipient_node_id": "recipient_" + str(6 - index // 3 if reverse else index // 3),
                     "status": "done"} for index in range(21)]
            result = rule_leads([], rows, [], victims)
            self.assertTrue(result["truncated"])
            return [item["source_record_ids"] for item in result["items"]]
        self.assertEqual(selected(False), selected(True))
