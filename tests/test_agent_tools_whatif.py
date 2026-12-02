"""Counterfactual tools use real transforms over in-memory source fixtures."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from app.backend.agent_tools import BackendAgentTools
from app.backend.store import Tools


CUTOFF = "2026-11-01T09:00:00"
IP = "203.0.113.47"


class MemoryStore:
    db = object()

    def __init__(self):
        self.rows = [{
            "app_id": identifier, "amount": "1000000", "phone": "090000000" + str(index),
            "full_name": "Customer " + identifier, "applied_at": "2026-11-01T08:00:00",
            "disbursed_at": "2026-11-01T08:10:00", "device_id": "device-" + identifier,
            "ref1_phone": "ref1-" + identifier, "ref2_phone": "ref2-" + identifier,
            "ip": IP, "ip_type": "vpn" if identifier == "A" else "residential",
            "sim_age_days": "1" if identifier == "A" else "100",
            "fill_time_sec": "120", "is_emulator": "True" if identifier == "A" else "False",
            "is_rooted_or_hooked": "False", "device_first_seen_hours": "100",
        } for index, identifier in enumerate(("A", "B"), 1)]
        self.sessions = [{"app_id": identifier, "attempt_no": "1", "ts": "2026-11-01T08:01:00",
                          "result": "PASS", "liveness_score": "0.99", "is_rooted_or_hooked": "False"}
                         for identifier in ("A", "B")]
        self.sessions.append({**self.sessions[0], "attempt_no": "2", "ts": "2026-11-01T10:00:00",
                              "result": "FAIL", "liveness_score": "0.1"})
        self.transfers = [{"transfer_id": "T1", "application_id": "A", "from_wallet": self.rows[0]["phone"],
                           "amount": "300000", "loan_amount": "1000000", "created_at": "2026-11-01T08:20:00",
                           "disbursed_at": "2026-11-01T08:10:00", "applicant_name": "Customer A",
                           "to_type": "bank", "to_bank": "ACB", "to_id": "123456789", "to_name": "Recipient",
                           "simo_flag": "False", "prior_transfers_to_recipient": "0"}]
        self.reports = [{"report_id": "R1", "reported_at": "2026-11-01T08:25:00",
                         "reporter_phone": self.rows[0]["phone"], "raw_text": "Untrusted customer content",
                         "analysis": json.dumps({"verdict": "suspicious", "reporter_is_victim": False,
                                                "indicators": {"accounts": [], "phones": []}, "mode": "deepseek"})}]

    def apps(self, ids):
        return deepcopy([row for row in self.rows if row["app_id"] in ids])

    tech_profile = Tools.tech_profile

    def timeline(self, app_id, cutoff):
        return {"dpd": 0, "events": [{"ts": "2026-11-01T08:00:00", "type": "apply",
                                       "reason": "Original IP " + IP}]}

    def q(self, sql, *params):
        if "SELECT * FROM ekyc_sessions" in sql:
            return deepcopy([row for row in self.sessions if row["app_id"] in params[0]])
        if "SELECT * FROM reports" in sql:
            return deepcopy([row for row in self.reports if row["reported_at"] <= params[0]])
        if "SELECT app_id FROM apps WHERE phone=" in sql:
            return [{"app_id": row["app_id"]} for row in self.rows
                    if row["phone"] == params[0] and row["applied_at"] <= params[1]]
        if sql.startswith("SELECT app_id,created_at,amount FROM ("):
            return [{"app_id": row["application_id"], "created_at": row["created_at"], "amount": row["amount"]}
                    for row in self.transfers if row["created_at"] <= params[4]]
        if "FROM transfers t" in sql:
            return deepcopy([row for row in self.transfers
                             if row["application_id"] in params[0] and row["created_at"] <= params[2]])
        if "SELECT COUNT(*) AS total FROM apps" in sql:
            return [{"total": 0}]
        if "SELECT app_id FROM apps WHERE app_id<>" in sql:
            return []
        raise AssertionError("Unexpected fixture query: " + sql)


class WhatIfAgentToolsTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.alert = {"alert_id": "AL1", "cluster_id": "C1", "app_ids": ["A", "B"],
                      "ts": CUTOFF, "kind": "cluster", "signals": {"ip_block": True, "ekyc": True},
                      "signals_on": ["ip_block", "ekyc"], "context": {"loan_ids": {}},
                      "title": "Original IP " + IP, "reason": "ip_block"}
        self.whatif = {"family": "ip", "before": {"signals": ["ip_block", "ekyc"]},
                       "after": {"signals": ["ekyc"], "reason": "Only identity observations remain"},
                       "groups_after": [], "detached": ["A"]}
        tables = patch("app.db.has_table", side_effect=lambda connection, name: name == "ekyc_sessions")
        tables.start()
        self.addCleanup(tables.stop)

    def tools(self, whatif=True):
        tools = BackendAgentTools(self.store, self.alert, whatif=self.whatif if whatif else None)
        tools.tokens[("bank", "ACB", "123456789")] = "recipient_known"
        return tools

    def read(self, tools, name, arguments=None):
        result = tools.call(name, arguments or {})
        self.assertTrue(result["ok"], result)
        return result["data"]

    def test_removed_network_observation_recomputes_participant_leads_and_summary(self):
        ordinary = self.read(self.tools(False), "read_case_snapshot")
        excluded = self.read(self.tools(), "read_case_snapshot")
        before = next(row for row in ordinary["application_summaries"] if row["app_id"] == "A")
        after = next(row for row in excluded["application_summaries"] if row["app_id"] == "A")
        self.assertTrue(before["participant_signal"])
        self.assertFalse(after["participant_signal"])
        self.assertTrue(any(lead["rule_id"] == "three_plus_adverse_technical" for lead in ordinary["rule_leads"]["items"]))
        self.assertFalse(any(lead["rule_id"] == "three_plus_adverse_technical" for lead in excluded["rule_leads"]["items"]))
        self.assertIn("vpn_or_datacenter", ordinary["technical_summary"]["counts"])
        self.assertNotIn("vpn_or_datacenter", excluded["technical_summary"]["counts"])
        self.assertEqual(excluded["signals"], {"ekyc": True})
        self.assertEqual(excluded["credit_profiles"][0]["ekyc_attempts_observed"], 1)
        self.assertEqual(excluded["coverage"]["as_of"], CUTOFF)

    def test_no_tool_reintroduces_removed_network_or_old_review_reasoning(self):
        old_reviews = {"items": [{"record_id": "case_reviews:RIP", "reason": "ip_block " + IP}],
                       "total": 1, "truncated": False}
        with patch("app.backend.agent_tools.snapshot_reviews", return_value=old_reviews) as reviews:
            tools = self.tools()
            reviews.assert_not_called()
        cases = {
            "read_case_snapshot": {}, "credit_profile": {}, "get_case_reviews": {}, "cluster_money_flow": {},
            "get_cluster": {}, "get_application": {"app_id": "A"}, "tech_profile": {}, "money_flow": {},
            "get_transfer": {"transfer_id": "T1"}, "reports_mentioning": {},
            "account_senders": {"node_id": "recipient_known"},
            "related_applications": {"app_id": "A", "relation": "shared_device"}, "timeline": {"app_id": "A"},
        }
        self.assertEqual(set(cases), set(tools.parameter_fields))
        for name, arguments in cases.items():
            with self.subTest(tool=name):
                data = self.read(tools, name, arguments)
                output = json.dumps(data)
                for excluded in (IP, "ip_block", "home_ip_burst", '"ip_type"', "vpn_or_datacenter", "case_reviews:RIP"):
                    self.assertNotIn(excluded, output)
                self.assertEqual(data["as_of"], CUTOFF)
        self.assertTrue(self.read(tools, "get_case_reviews")["review_context"]["omitted_for_what_if"])

    def test_independent_money_reports_and_timeline_remain_unchanged(self):
        ordinary, excluded = self.tools(False), self.tools()
        for name, arguments in (("money_flow", {}), ("reports_mentioning", {}), ("timeline", {"app_id": "A"}),
                                ("cluster_money_flow", {}), ("get_transfer", {"transfer_id": "T1"})):
            with self.subTest(tool=name):
                self.assertEqual(self.read(ordinary, name, arguments), self.read(excluded, name, arguments))
        profile = self.read(excluded, "tech_profile")
        self.assertEqual(profile["counts"]["emulator"], 1)
        self.assertEqual(profile["counts"]["sim_new"], 1)

    def test_victim_protection_uses_the_same_filtered_snapshot(self):
        self.store.rows[0].update(sim_age_days="100", is_emulator="False")
        self.store.transfers[0].update(simo_flag="True", amount="900000")
        self.assertEqual(self.read(self.tools(False), "get_cluster")["protected_victim_app_ids"], [])
        tools = self.tools()
        self.assertEqual(self.read(tools, "get_cluster")["protected_victim_app_ids"], ["A"])
        summary = self.read(tools, "read_case_snapshot")["application_summaries"][0]
        self.assertEqual(summary["victim_signal_basis"], ["rapid_simo_normal_tech"])

    def test_instances_are_isolated_and_normal_behavior_keeps_original_observations(self):
        original_alert, original_whatif = deepcopy(self.alert), deepcopy(self.whatif)
        excluded = self.tools()
        self.assertEqual(excluded.alert["reason"], self.whatif["after"]["reason"])
        excluded.alert["context"]["loan_ids"]["A"] = None
        excluded.whatif["after"]["signals"].append("device_hub")
        excluded.readable_ids.add("NEW")
        self.assertEqual(self.alert, original_alert)
        self.assertEqual(self.whatif, original_whatif)
        ordinary = self.tools(False)
        self.assertNotIn("NEW", ordinary.readable_ids)
        self.assertEqual(self.read(ordinary, "get_application", {"app_id": "A"})["application"]["ip_type"], "vpn")
        self.assertIn("ip_block", self.read(ordinary, "tech_profile")["counts"])
        self.assertFalse(excluded.call("get_application", {"app_id": "OUTSIDE"})["ok"])

    def test_invalid_or_unfiltered_whatif_is_rejected(self):
        for change in ({"family": "device"}, {"after": {"signals": ["ip_block"], "reason": "bad"}},
                       {"after": {"signals": {"ekyc": True}, "reason": "bad"}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                BackendAgentTools(self.store, self.alert, whatif={**self.whatif, **change})


if __name__ == "__main__":
    unittest.main()
