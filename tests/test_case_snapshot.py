import json
import unittest

from app.backend.agent_tools import BackendAgentTools
from app.backend.store import Tools
from app.agents.investigation.schemas import CaseSubmission
from app.agents.investigation.assessments import observed_records

import test_backend_integration as fixtures
from test_investigation import submission


class CaseSnapshotTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.BackendIntegrationTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.store = Tools(fixture.database)
        self.addCleanup(self.store.db.close)
        self.store.run("CREATE TABLE ekyc_sessions(app_id TEXT,attempt_no TEXT,ts TEXT,result TEXT,liveness_score TEXT,is_rooted_or_hooked TEXT)")
        self.store.run("INSERT INTO ekyc_sessions VALUES ('A','1','2026-11-01T08:00:00','PASS','0.98','False')")

    def tools(self):
        return BackendAgentTools(self.store, self.store.alert("AL1"))

    def clear_self_report(self):
        rows = self.store.q("SELECT report_id,analysis FROM reports")
        for row in rows:
            data = json.loads(row["analysis"])
            data["reporter_is_victim"] = False
            self.store.run("UPDATE reports SET analysis=? WHERE report_id=?", json.dumps(data), row["report_id"])

    def test_bundle_covers_same_money_and_cutoff_without_raw_identifiers(self):
        tools = self.tools()
        snapshot = tools.call("read_case_snapshot", {})
        self.assertTrue(snapshot["ok"], snapshot)
        data = snapshot["data"]
        old = tools.call("cluster_money_flow", {})["data"]
        self.assertEqual(data["totals"], old["totals"])
        self.assertEqual(data["transfers"], old["transfers"])
        self.assertEqual([row["report_id"] for row in data["reports"]], ["R1"])
        self.assertEqual(data["credit_profiles"][0]["ekyc_attempts_observed"], 1)
        self.assertEqual(data["protected_victim_app_ids"], ["A"])
        self.assertTrue(data["application_summaries"][0]["possible_victim_signal"])
        records = observed_records(data)
        self.assertIn("apps:A", records)
        self.assertIn("transfers:CK00001", records)
        self.assertIn("credit_snapshot:A", records)
        for private in ("PRIVATE", "001234567890", "0900000001", "012345678901", "CK00002", "R2"):
            self.assertNotIn(private, json.dumps(snapshot))

    def test_ordinary_reads_send_protection_ids_without_repeating_report_rows(self):
        data = self.tools().call("get_cluster", {})["data"]
        self.assertEqual(data["protected_victim_app_ids"], ["A"])
        self.assertNotIn("reports", data)

    def test_scope_and_pagination_are_explicit(self):
        tools = self.tools()
        for arguments in ({"app_ids": ["OUTSIDE"]}, {"app_ids": ["A", "A"]}, {"cluster_id": "OTHER"}):
            self.assertFalse(tools.call("read_case_snapshot", arguments)["ok"])
        self.store.run("UPDATE transfers SET created_at='2026-11-01T08:21:00' WHERE transfer_id='CK00002'")
        page = self.tools().call("read_case_snapshot", {"limit": 1})["data"]
        self.assertEqual(page["totals"]["transfer_count"], 2)
        self.assertEqual(len(page["transfers"]), 1)
        self.assertTrue(page["truncated"])
        self.assertEqual(page["next_offset"], 1)
        self.assertTrue(page["coverage"]["aggregates_cover_all_scope_transfers"])

    def test_rapid_simo_and_normal_tech_protect_borrower_without_self_report(self):
        self.clear_self_report()
        self.store.run("UPDATE transfers SET simo_flag='True',amount='800000' WHERE transfer_id='CK00001'")
        tools = self.tools()
        row = tools.call("read_case_snapshot", {})["data"]["application_summaries"][0]
        self.assertEqual(row["victim_signal_basis"], ["rapid_simo_normal_tech"])
        self.assertEqual(row["rapid_simo_ratio"], 0.8)
        self.assertEqual(row["rapid_simo_amount"], 800000)
        self.assertTrue(row["normal_technical_profile"])
        case = CaseSubmission.model_validate(submission("unused", verdict="fraud_ring", members=["A"]))
        with self.assertRaisesRegex(ValueError, "Dấu hiệu nạn nhân"):
            tools.validate_case(case, [])

    def test_held_and_non_simo_transfers_do_not_create_rapid_simo_evidence(self):
        self.clear_self_report()
        no_simo = self.tools().call("read_case_snapshot", {})["data"]["application_summaries"][0]
        self.assertFalse(no_simo["possible_victim_signal"])
        self.store.run("ALTER TABLE transfers ADD COLUMN status TEXT DEFAULT 'done'")
        self.store.run("UPDATE transfers SET simo_flag='True',status='held' WHERE transfer_id='CK00001'")
        held = self.tools().call("read_case_snapshot", {})["data"]
        self.assertEqual(held["totals"]["held_transfer_count"], 1)
        self.assertEqual(held["application_summaries"][0]["rapid_simo_amount"], 0)
        self.assertFalse(held["application_summaries"][0]["possible_victim_signal"])

    def test_same_or_unknown_recipient_name_does_not_cancel_simo_victim_support(self):
        self.clear_self_report()
        self.store.run("UPDATE transfers SET simo_flag='True',amount='800000' WHERE transfer_id='CK00001'")
        for name, expected_match in (("PRIVATE NAME", True), ("", None)):
            with self.subTest(recipient_name_match=expected_match):
                self.store.run("UPDATE transfers SET to_name=? WHERE transfer_id='CK00001'", name)
                tools = self.tools()
                data = tools.call("read_case_snapshot", {})["data"]
                self.assertIs(data["transfers"][0]["recipient_name_matches_applicant"], expected_match)
                row = data["application_summaries"][0]
                self.assertEqual(row["victim_signal_basis"], ["rapid_simo_normal_tech"])
                self.assertEqual(row["rapid_simo_amount"], 800000)
                self.assertEqual(row["victim_signal_source_refs"], ["transfers:CK00001"])
                self.assertEqual(data["protected_victim_app_ids"], ["A"])
                case = CaseSubmission.model_validate(submission("unused", verdict="fraud_ring", members=["A"]))
                with self.assertRaisesRegex(ValueError, "Dấu hiệu nạn nhân"):
                    tools.validate_case(case, [])

    def test_same_account_number_in_different_banks_is_not_one_simo_recipient(self):
        self.clear_self_report()
        self.store.run("UPDATE transfers SET simo_flag='True',amount='450000'")
        self.store.run("UPDATE transfers SET created_at='2026-11-01T08:21:00',to_bank='VCB' WHERE transfer_id='CK00002'")
        data = self.tools().call("read_case_snapshot", {})["data"]
        self.assertEqual(len({row["recipient_node_id"] for row in data["transfers"]}), 2)
        row = data["application_summaries"][0]
        self.assertEqual(row["rapid_simo_amount"], 450000)
        self.assertEqual(len(row["victim_signal_source_refs"]), 1)
        self.assertFalse(row["possible_victim_signal"])
        self.assertEqual(data["protected_victim_app_ids"], [])

    def test_hook_observed_before_cutoff_blocks_normal_tech_victim_signal(self):
        self.clear_self_report()
        self.store.run("UPDATE transfers SET simo_flag='True',amount='800000' WHERE transfer_id='CK00001'")
        self.store.run("UPDATE ekyc_sessions SET is_rooted_or_hooked='True' WHERE app_id='A'")
        data = self.tools().call("read_case_snapshot", {})["data"]
        self.assertIn("suspicious_ekyc", data["technical_profiles"][0]["adverse_signals"])
        self.assertFalse(data["application_summaries"][0]["normal_technical_profile"])
        self.assertFalse(data["application_summaries"][0]["possible_victim_signal"])
        self.assertEqual(data["protected_victim_app_ids"], [])

    def test_split_flows_to_different_warned_accounts_do_not_become_one_victim_pattern(self):
        self.clear_self_report()
        self.store.run("UPDATE transfers SET simo_flag='True',amount='450000'")
        self.store.run("UPDATE transfers SET created_at='2026-11-01T08:21:00',to_id='009999999999' WHERE transfer_id='CK00002'")
        row = self.tools().call("read_case_snapshot", {})["data"]["application_summaries"][0]
        self.assertEqual(row["rapid_simo_amount"], 450000)
        self.assertEqual(row["rapid_simo_ratio"], 0.45)
        self.assertFalse(row["possible_victim_signal"])

    def test_unknown_or_adverse_technical_observations_are_not_normal(self):
        self.clear_self_report()
        self.store.run("UPDATE transfers SET simo_flag='True' WHERE transfer_id='CK00001'")
        for field, value in (("is_emulator", "True"), ("is_emulator", "unknown"), ("sim_age_days", "NaN")):
            with self.subTest(field=field, value=value):
                self.store.run("UPDATE apps SET is_emulator='False',sim_age_days='100'")
                self.store.run(f"UPDATE apps SET {field}=?", value)
                data = self.tools().call("read_case_snapshot", {})["data"]
                self.assertFalse(data["application_summaries"][0]["normal_technical_profile"])
                self.assertFalse(data["application_summaries"][0]["possible_victim_signal"])
        self.store.run("UPDATE apps SET is_emulator='False',sim_age_days='100'")
        self.store.run("DELETE FROM ekyc_sessions")
        data = self.tools().call("read_case_snapshot", {})["data"]
        self.assertIn("timestamped_ekyc", data["technical_profiles"][0]["unknown_observations"])
        self.assertFalse(data["application_summaries"][0]["possible_victim_signal"])

    def test_future_ekyc_and_cumulative_app_field_do_not_change_cutoff_signal(self):
        self.clear_self_report()
        self.store.run("UPDATE transfers SET simo_flag='True' WHERE transfer_id='CK00001'")
        self.store.run("UPDATE apps SET is_rooted_or_hooked='True'")
        self.store.run("INSERT INTO ekyc_sessions VALUES ('A','2','2026-11-01T10:00:00','FAIL','0.1','True')")
        data = self.tools().call("read_case_snapshot", {})["data"]
        self.assertTrue(data["application_summaries"][0]["normal_technical_profile"])
        self.assertTrue(data["application_summaries"][0]["possible_victim_signal"])
        self.assertEqual(data["credit_profiles"][0]["source_refs"], ["ekyc_sessions:A:1"])

    def test_victim_guard_does_not_lose_reporters_beyond_first_fifty_rows(self):
        app = self.store.apps(["A"])[0]
        app.update(app_id="B", phone="0900000004")
        names = list(app)
        self.store.run("INSERT INTO apps (" + ",".join(names) + ") VALUES (" + ",".join("?" for _ in names) + ")", *app.values())
        self.store.run("UPDATE alerts SET app_ids=?", json.dumps(["A", "B"]))
        analysis = self.store.q("SELECT analysis FROM reports WHERE report_id='R1'")[0]["analysis"]
        for index in range(49):
            self.store.run("INSERT INTO reports VALUES (?,?,?,?,?,?)", f"RX{index:03}", "2026-11-01T08:26:00", "0900000001", "app", "test", analysis)
        self.store.run("INSERT INTO reports VALUES ('RZB','2026-11-01T08:59:00','0900000004','app','test',?)", analysis)
        tools = self.tools()
        data = tools.call("read_case_snapshot", {})["data"]
        self.assertEqual(len(data["reports"]), 50)
        self.assertTrue(data["coverage"]["report_evidence_truncated"])
        self.assertEqual(data["protected_victim_app_ids"], ["A", "B"])
        self.assertEqual(data["technical_summary"]["shared_device_count"], 1)
        self.assertEqual(data["technical_summary"]["shared_reference_count"], 2)
        self.assertEqual(data["technical_summary"]["max_reference_applications"], 2)
        case = CaseSubmission.model_validate(submission("unused", verdict="fraud_ring", members=["B"]))
        with self.assertRaisesRegex(ValueError, "Dấu hiệu nạn nhân"):
            tools.validate_case(case, [])


class ParticipantSignalTests(unittest.TestCase):
    def test_participant_signal_needs_individual_evidence_and_spares_victims(self):
        from app.backend.evidence.case_snapshot import participant_signals
        tech = [{"app_id": a, "record_id": "technical_snapshot:" + a, "adverse_signals": adv}
                for a, adv in [("A", ["vpn_or_datacenter", "new_sim", "emulator"]), ("B", []), ("C", []), ("D", []), ("E", [])]]
        transfers = [{"app_id": a, "record_id": "transfers:" + a, "recipient_node_id": "hub", "status": "done"} for a in "BCD"]
        transfers.append({"app_id": "E", "record_id": "transfers:E", "recipient_node_id": "solo", "status": "done"})
        victims = {a: {"possible_victim_signal": a == "D"} for a in "ABCDE"}
        out = participant_signals(transfers, tech, victims)
        self.assertEqual(out["A"]["participant_signal_basis"], ["three_plus_adverse_technical"])
        self.assertEqual(out["B"]["participant_signal_refs"], ["transfers:B"])
        self.assertFalse(out["D"]["participant_signal"])  # protected victim
        self.assertFalse(out["E"]["participant_signal"])
