import json
import unittest

from app.backend.agent_tools import BackendAgentTools
from app.backend.evidence.relations import attach_coordination
from app.backend.store import Tools

import test_backend_integration as fixtures


class BackendRelationsTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.BackendIntegrationTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.store = Tools(fixture.database)
        self.addCleanup(self.store.db.close)

    def add_application(self, identifier, **changes):
        row = dict(self.store.apps(["A"])[0], app_id=identifier, **changes)
        self.store.run("INSERT INTO apps (" + ",".join(row) + ") VALUES ("
                       + ",".join("?" for _ in row) + ")", *row.values())

    def tools(self):
        return BackendAgentTools(self.store, self.store.alert("AL1"))

    def related(self, tools, **arguments):
        result = tools.call("related_applications", {"app_id": "A", "relation": "shared_device", **arguments})
        self.assertTrue(result["ok"], result)
        return result["data"]

    def test_device_links_have_source_attribution_without_private_values(self):
        self.add_application("B", phone="0900000011")
        self.add_application("C", device_id="OTHER PRIVATE DEVICE")
        tools = self.tools()
        data = self.related(tools)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["application_relations"], [{
            "record_id": "application_relation:shared_device:A:B", "app_ids": ["A", "B"],
            "relation_type": "shared_device", "source_refs": ["apps:A", "apps:B"],
        }])
        self.assertEqual(data["readable_app_ids"], ["A", "B"])
        self.assertTrue(data["assessment_scope_unchanged"])
        self.assertEqual(tools.assessment_scope("B"), ["A"])
        self.assertTrue(tools.call("get_application", {"app_id": "B"})["ok"])
        for private in ("PRIVATE", "0900000001", "0900000011", "0900000002", "012345678901"):
            self.assertNotIn(private, json.dumps(data))

    def test_reference_links_cross_positions_and_count_each_peer_once(self):
        self.add_application("B", ref1_phone="0900000003", ref2_phone="0900000002")
        self.add_application("C", ref1_phone="0900000003", ref2_phone="")
        self.add_application("D", ref1_phone="", ref2_phone="")
        data = self.related(self.tools(), relation="shared_reference")
        self.assertEqual(data["total"], 2)
        self.assertEqual([record["app_ids"] for record in data["application_relations"]], [["A", "B"], ["A", "C"]])
        self.assertNotIn("0900000003", json.dumps(data))

    def test_cutoff_compares_instants_and_keeps_equal_timestamp(self):
        self.add_application("BEFORE", applied_at="2026-11-01T01:59:59Z")
        self.add_application("EQUAL", applied_at="2026-11-01T02:00:00+00:00")
        self.add_application("FUTURE_UTC", applied_at="2026-11-01T02:00:01+00:00")
        self.add_application("FUTURE_LOCAL", applied_at="2026-11-01T09:00:01")
        data = self.related(self.tools())
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["readable_app_ids"], ["A", "BEFORE", "EQUAL"])
        self.assertNotIn("FUTURE", json.dumps(data))

    def test_pagination_is_stable_and_empty_page_preserves_total(self):
        for identifier in ("D", "B", "C"):
            self.add_application(identifier)
        tools = self.tools()
        first = self.related(tools, limit=1)
        second = self.related(tools, offset=first["next_offset"], limit=1)
        self.assertEqual(first["application_relations"][0]["app_ids"], ["A", "B"])
        self.assertEqual(second["application_relations"][0]["app_ids"], ["A", "C"])
        self.assertTrue(second["truncated"])
        self.assertEqual(second["next_offset"], 2)
        final = self.related(tools, offset=2, limit=1)
        self.assertFalse(final["truncated"])
        self.assertIsNone(final["next_offset"])
        empty = self.related(tools, offset=99, limit=1)
        self.assertEqual(empty["total"], 3)
        self.assertEqual(empty["application_relations"], [])
        self.assertFalse(empty["truncated"])

    def test_discovered_application_can_anchor_another_relation_without_changing_assessments(self):
        self.add_application("B", ref1_phone="0900000044", ref2_phone="")
        self.add_application("C", device_id="OTHER DEVICE", ref1_phone="", ref2_phone="0900000044")
        tools = self.tools()
        self.related(tools)
        second = self.related(tools, app_id="B", relation="shared_reference")
        self.assertEqual(second["application_relations"][0]["app_ids"], ["B", "C"])
        self.assertTrue(tools.call("get_application", {"app_id": "C"})["ok"])
        self.assertEqual(tools.ids, ["A"])
        self.assertEqual(tools.assessment_scope("C"), ["A"])

    def test_readable_application_cap_does_not_hide_remaining_peers(self):
        row = dict(self.store.apps(["A"])[0])
        columns = list(row)
        self.store.db.executemany("INSERT INTO apps (" + ",".join(columns) + ") VALUES ("
                                 + ",".join("?" for _ in columns) + ")",
                                 [["P" + str(number).zfill(3) if key == "app_id" else row[key] for key in columns]
                                  for number in range(103)])
        tools = self.tools()
        self.related(tools, limit=50)
        second = self.related(tools, offset=50, limit=50)
        self.assertEqual(second["total"], 103)
        self.assertEqual(len(second["readable_app_ids"]), 100)
        self.assertEqual(second["unreadable_app_ids"], ["P099"])
        self.assertTrue(second["truncated"])
        final = self.related(tools, offset=100, limit=50)
        self.assertEqual(final["unreadable_app_ids"], ["P100", "P101", "P102"])
        self.assertFalse(final["truncated"])
        self.assertEqual(len(tools.readable_ids), 100)
        self.assertFalse(tools.call("get_application", {"app_id": "P102"})["ok"])

    def test_newly_readable_peer_keeps_its_own_victim_protection(self):
        self.add_application("B", phone="0900000022")
        self.store.run("INSERT INTO reports VALUES (?,?,?,?,?,?)", "RB", "2026-11-01T08:30:00",
                       "0900000022", "app", "PRIVATE VICTIM REPORT",
                       json.dumps({"verdict": "scam", "reporter_is_victim": True,
                                   "indicators": {"accounts": [], "phones": []}, "mode": "mock"}))
        tools = self.tools()
        data = self.related(tools)
        self.assertEqual(data["protected_victim_app_ids"], ["A", "B"])
        self.assertEqual(data["application_relations"][0]["source_refs"], ["apps:A", "apps:B"])
        self.assertEqual(tools.assessment_scope("B"), ["A"])

    def test_discovered_peer_recipient_reports_keep_cutoff_and_bank_scope(self):
        self.add_application("B", phone="0900000022")
        transfer = dict(self.store.q("SELECT * FROM transfers WHERE transfer_id='CK00001'")[0],
                        transfer_id="CK_PEER", from_wallet="0900000022", to_id="009876543210")
        self.store.run("INSERT INTO transfers (" + ",".join(transfer) + ") VALUES ("
                       + ",".join("?" for _ in transfer) + ")", *transfer.values())
        for identifier, timestamp, bank in (("R_PEER", "2026-11-01T08:30:00", "ACB"),
                                             ("R_WRONG_BANK", "2026-11-01T08:31:00", "TCB"),
                                             ("R_FUTURE", "2026-11-03T08:30:00", "ACB")):
            self.store.run("INSERT INTO reports VALUES (?,?,?,?,?,?)", identifier, timestamp,
                           "0900000099", "app", "PRIVATE EXTERNAL REPORT",
                           json.dumps({"verdict": "scam", "reporter_is_victim": True, "mode": "mock",
                                       "indicators": {"accounts": ["009876543210"], "phones": []},
                                       "canonical_indicators": ["account:bank:" + bank + ":009876543210"]}))
        tools = self.tools()
        self.assertEqual([row["report_id"] for row in tools.reports()], ["R1"])
        self.related(tools)
        result = tools.call("money_flow", {"app_ids": ["B"]})
        self.assertTrue(result["ok"], result)
        row = result["data"]["transfers"][0]
        self.assertEqual(row["transfer_id"], "CK_PEER")
        self.assertEqual(row["report_ids"], ["R_PEER"])
        self.assertEqual(row["reported_recipient_count"], 1)
        self.assertEqual(row["verified_reported_recipient_count"], 0)
        snapshot = tools.call("read_case_snapshot", {"app_ids": ["B"]})
        self.assertTrue(snapshot["ok"], snapshot)
        report = next(row for row in snapshot["data"]["reports"] if row["report_id"] == "R_PEER")
        self.assertEqual(report["record_id"], "reports:R_PEER")
        self.assertEqual(report["related_app_ids"], ["B"])
        self.assertEqual(snapshot["data"]["application_summaries"][0]["report_ids"], ["R_PEER"])
        self.assertNotIn("R_WRONG_BANK", json.dumps(snapshot))
        self.assertNotIn("R_FUTURE", json.dumps(snapshot))
        self.assertEqual(tools.assessment_scope("B"), ["A"])

    def test_missing_values_do_not_form_links_and_arguments_require_readable_anchor(self):
        self.store.run("UPDATE apps SET device_id='  ',ref1_phone='  ',ref2_phone='' WHERE app_id='A'")
        self.add_application("B")
        tools = self.tools()
        for relation in ("shared_device", "shared_reference"):
            self.assertEqual(self.related(tools, relation=relation)["total"], 0)
        for arguments in ({}, {"app_id": "A"}, {"relation": "shared_device"},
                          {"app_id": "B", "relation": "shared_device"},
                          {"app_id": "A", "relation": "suspected_participant"},
                          {"app_id": "A", "relation": "shared_device", "limit": 51},
                          {"app_id": "A", "relation": "shared_device", "offset": -1}):
            self.assertFalse(tools.call("related_applications", arguments)["ok"], arguments)
        definition = next(item for item in tools.definitions if item["name"] == "related_applications")
        self.assertEqual(definition["parameters"]["required"], ["app_id", "relation"])


class CoordinationSnapshotTests(unittest.TestCase):
    def test_each_app_gets_its_own_peer_facts_and_original_source_ids(self):
        apps = [
            {"app_id": "A", "device_id": "PRIVATE_DEVICE", "ref1_phone": "PRIVATE_REF", "ref2_phone": ""},
            {"app_id": "B", "device_id": "PRIVATE_DEVICE", "ref1_phone": "", "ref2_phone": ""},
            {"app_id": "C", "device_id": "OTHER_DEVICE", "ref1_phone": "", "ref2_phone": "PRIVATE_REF"},
            {"app_id": "D", "device_id": "  ", "ref1_phone": "  ", "ref2_phone": ""},
            {"app_id": "E", "device_id": "  ", "ref1_phone": "", "ref2_phone": "  "},
        ]
        profiles = [{"app_id": app["app_id"], "source_refs": ["khach_loans:KL" + app["app_id"]]} for app in apps]
        attach_coordination(profiles, apps)
        self.assertEqual(profiles[0]["shared_device_peer_app_ids"], ["B"])
        self.assertEqual(profiles[0]["shared_reference_peer_app_ids"], ["C"])
        self.assertEqual(profiles[1]["shared_reference_peer_count"], 0)
        self.assertEqual(profiles[2]["shared_reference_peer_app_ids"], ["A"])
        self.assertEqual(profiles[3]["shared_device_peer_count"], 0)
        self.assertEqual(profiles[3]["shared_reference_peer_count"], 0)
        self.assertEqual(profiles[4]["shared_device_peer_count"], 0)
        self.assertEqual(profiles[4]["shared_reference_peer_count"], 0)
        self.assertEqual(profiles[0]["source_refs"], ["khach_loans:KLA", "apps:A", "apps:B", "apps:C"])
        self.assertNotIn("PRIVATE", json.dumps(profiles))

    def test_peer_details_are_bounded_but_counts_cover_entire_snapshot(self):
        apps = [{"app_id": "A" + str(number).zfill(2), "device_id": "PRIVATE_DEVICE",
                 "ref1_phone": "PRIVATE_REF", "ref2_phone": "PRIVATE_REF"} for number in range(23)]
        profiles = [{"app_id": app["app_id"], "source_refs": []} for app in apps]
        attach_coordination(profiles, list(reversed(apps)))
        for kind in ("shared_device", "shared_reference"):
            self.assertEqual(profiles[0][kind + "_peer_count"], 22)
            self.assertEqual(profiles[0][kind + "_peer_app_ids"], ["A" + str(number).zfill(2) for number in range(1, 21)])
            self.assertTrue(profiles[0][kind + "_peers_truncated"])
        self.assertEqual(len(profiles[0]["source_refs"]), 21)
        self.assertEqual(profiles[0]["coordination_scope"], "current_snapshot")
