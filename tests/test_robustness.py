# path: tests/test_robustness.py
import re
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

from app.backend.evidence import robustness as R
from app.backend.cases.reviews import fragile_guard, source_records
from fastapi import HTTPException


class FamilyTests(unittest.TestCase):
    def test_every_engine_signal_belongs_to_exactly_one_family(self):
        source = Path("app/engine/engine.py").read_text(encoding="utf-8")
        block = source[source.index("signals = {"):source.index("}", source.index("signals = {"))]
        engine_signals = set(re.findall(r'"(\w+)":', block))
        self.assertTrue(engine_signals)
        for s in engine_signals:
            owners = [f for f, spec in R.FAMILIES.items() if s in spec["signals"]]
            self.assertEqual(len(owners), 1, s)

    def test_catalog_covers_every_family(self):
        for family in R.FAMILIES:
            entry = R.CATALOG[family]
            self.assertTrue(entry["label"] and entry["benign"] and entry["questions"], family)


class SignalAblationTests(unittest.TestCase):
    def test_ip_only_cluster_loses_basis(self):   # dạng C00008: chỉ dải IP + eKYC
        result = R.drop_signals(["ekyc", "ip_block"], 0, "ip")
        self.assertEqual((result["before"]["decision"], result["after"]["decision"]), ("investigate", "skip"))
        self.assertEqual(result["remaining"], ["ekyc"])
        verdict = R.robustness(["ekyc", "ip_block"], 0)
        self.assertEqual(verdict["label"], "fragile")
        self.assertEqual(set(verdict["critical"]), {"ip", "ekyc"})

    def test_sim_farm_ring_stays_solid(self):   # dạng C00013: trại SIM + VPN
        signals = ["ekyc", "emulator", "fpd_cluster", "ip_block", "sim_block"]
        self.assertEqual(R.drop_signals(signals, 0, "ip")["after"]["decision"], "investigate")
        verdict = R.robustness(signals, 0)
        self.assertEqual((verdict["label"], verdict["critical"]), ("solid", []))

    def test_reports_do_not_make_alert_solid(self):   # tin báo cũng cần xác minh → chỉ báo kèm, không tự thành "vững"
        verdict = R.robustness(["shared_recipient"], 2)
        self.assertEqual((verdict["label"], verdict["n_reports"]), ("fragile", 2))

    def test_unknown_family_rejected(self):
        with self.assertRaises(ValueError):
            R.what_if([], 0, ["A"], {}, "rpt")


class GroupSplitTests(unittest.TestCase):
    def test_dropping_ip_detaches_member_linked_only_by_ip(self):
        keys = {("ip", "10.0.0.0/24"): {"A", "B"}, ("dev", "D1"): {"B", "C"}}
        out = R.what_if(["ip_block", "device_hub"], 0, ["A", "B", "C"], keys, "ip")
        self.assertEqual(out["groups_after"], [{"app_ids": ["B", "C"], "links": ["Thiết bị"]}])
        self.assertEqual(out["detached"], ["A"])
        self.assertEqual(out["after"]["decision"], "investigate")   # chung thiết bị là tín hiệu mạnh

    def test_keys_outside_alert_and_single_member_keys_ignored(self):
        keys = {("ip", "x"): {"A", "Z"}, ("dev", "d"): {"A"}}
        out = R.what_if(["ip_block"], 0, ["A", "B"], keys, "ip")
        self.assertEqual(out["groups_after"], [])
        self.assertEqual(out["detached"], [])

    def test_report_connecting_different_recipients_survives_dropping_ip(self):
        keys = {("ip", "x"): {"A", "B", "C"}, ("rcv", "recipient_1"): {"A"},
                ("rcv", "recipient_2"): {"B"}}
        reported = {"TB1": {"rcv:recipient_1", "rcv:recipient_2"}}
        original = deepcopy((keys, reported))
        out = R.what_if(["ip_block", "ekyc"], 1, ["A", "B", "C"], keys, "ip", reported=reported)
        self.assertEqual(out["groups_after"], [{"app_ids": ["A", "B"], "links": ["Nơi nhận tiền", "Tin báo"]}])
        self.assertEqual(out["detached"], ["C"])
        self.assertEqual((keys, reported), original)

    def test_report_connects_reporter_to_recipient_and_ignores_outside_targets(self):
        keys = {("ip", "x"): {"A", "B"}, ("rcv", "recipient_1"): {"B"}}
        out = R.what_if(["ip_block", "ekyc"], 1, ["A", "B"], keys, "ip",
                        reported={"TB1": {"A", "rcv:recipient_1", "Z", "rcv:missing"}})
        self.assertEqual(out["groups_after"][0]["app_ids"], ["A", "B"])
        self.assertEqual(out["detached"], [])

    def test_dropping_recipient_cuts_app_edges_but_keeps_direct_report_edges(self):
        keys = {("rcv", "recipient_1"): {"A", "B"}}
        via_recipient = R.what_if(["shared_recipient"], 1, ["A", "B"], keys, "recipient",
                                 reported={"TB1": {"A", "rcv:recipient_1"}})
        self.assertEqual(via_recipient["groups_after"], [])
        self.assertEqual(via_recipient["detached"], ["A", "B"])
        direct = R.what_if(["shared_recipient"], 1, ["A", "B"], keys, "recipient",
                          reported={"TB1": {"A", "B", "rcv:recipient_1"}})
        self.assertEqual(direct["groups_after"], [{"app_ids": ["A", "B"], "links": ["Tin báo"]}])
        self.assertEqual(direct["detached"], [])



class IndependentRefTests(unittest.TestCase):
    def setUp(self):
        self.transfer = {"record_id": "transfers:CK1", "transfer_id": "CK1", "app_id": "A",
                         "source": {"table": "transfers", "id": "CK1"}, "status": "done",
                         "amount": 900, "loan_amount": 1000, "minutes_after_disbursal": 10,
                         "recipient_name_matches_applicant": False, "recipient_node_id": "recipient_1"}
        self.alert = {"kind": "cluster", "signals_on": ["ip_block", "ekyc"], "n_reports": 0, "app_ids": ["A", "B"]}

    def case(self, data, *, tool="read_case_snapshot", members=("A",)):
        return {"members": list(members), "application_assessments": [
            {"app_id": app_id, "role": "suspected_participant"} for app_id in members],
            "tool_steps": [{"name": tool, "result": {"ok": True, "data": data}}]}

    def check_guard(self, case, refs, *, allowed=False, alert=None):
        body = SimpleNamespace(outcome="confirmed", evidence_refs=refs)
        if allowed:
            fragile_guard(alert or self.alert, case, body)
        else:
            with self.assertRaises(HTTPException) as error:
                fragile_guard(alert or self.alert, case, body)
            self.assertEqual(error.exception.status_code, 409)

    def test_derived_snapshots_known_to_selected_version_cannot_bypass_guard(self):
        case = self.case({"technical_profiles": [{"record_id": "technical_snapshot:A", "app_id": "A",
                                                   "observations": {"ip_type": "vpn", "suspicious_ekyc": True}}],
                          "credit_profiles": [{"record_id": "credit_snapshot:A", "app_id": "A", "suspicious_ekyc": True}]})
        for ref in ("apps:A", "technical_snapshot:A", "credit_snapshot:A"):
            self.assertIn(ref, source_records(case, self.alert))
            self.check_guard(case, [ref])

    def test_known_id_of_normal_or_other_person_transfer_is_not_independent(self):
        normal = {**self.transfer, "amount": 100, "recipient_name_matches_applicant": True}
        for row in (normal, {**self.transfer, "app_id": "B"}):
            case = self.case({"transfers": [row]})
            self.assertIn("transfers:CK1", source_records(case, self.alert))
            self.check_guard(case, ["transfers:CK1"])

    def test_repeated_cashout_source_is_not_independent_of_cashout(self):
        case = self.case({"transfers": [self.transfer]})
        alert = {**self.alert, "signals_on": ["fast_out_stranger", "ip_block"]}
        self.check_guard(case, ["transfers:CK1"], alert=alert)

    def test_observed_independent_transfer_works_only_for_person_it_supports(self):
        case = self.case({"transfers": [self.transfer]})
        self.check_guard(case, ["transfers:CK1"], allowed=True)
        self.check_guard(self.case({"transfers": [self.transfer]}, members=("A", "B")), ["transfers:CK1"])

    def test_unread_wrong_source_or_unsupported_tool_cannot_supply_proof(self):
        for case in (self.case({}), self.case({"transfers": [{**self.transfer, "source": {"table": "transfers", "id": "CK2"}}]}),
                     self.case({"transfers": [self.transfer]}, tool="unrecognized_tool")):
            self.check_guard(case, ["transfers:CK1"])
        self.assertEqual(R.independent_refs(["transfers:CK1"], ["ip"]), [])

    def test_relation_requires_matching_provenance_and_different_family(self):
        relation = {"record_id": "application_relation:shared_device:A:B", "relation_type": "shared_device",
                    "app_ids": ["A", "B"], "source_refs": ["apps:A", "apps:B"]}
        case = self.case({"application_relations": [relation]}, tool="related_applications")
        self.check_guard(case, [relation["record_id"]], allowed=True)
        alert = {**self.alert, "signals_on": ["device_hub"]}
        self.check_guard(case, [relation["record_id"]], alert=alert)
        bad = self.case({"application_relations": [{**relation, "source_refs": ["apps:B"]}]}, tool="related_applications")
        self.check_guard(bad, [relation["record_id"]])

    def test_report_requires_verification_and_exact_match_to_person_transfer(self):
        report = {"record_id": "reports:TB1", "report_id": "TB1", "source": {"table": "reports", "id": "TB1"},
                  "verification_status": "verified", "verdict": "scam",
                  "recipient_match_basis": {"recipient_1": "bank_qualified_identifier"}}
        case = self.case({"reports": [report], "transfers": [self.transfer]})
        self.check_guard(case, ["reports:TB1"], allowed=True)
        for changes in ({"verification_status": "unverified"},
                        {"recipient_match_basis": {"recipient_1": "identifier_only_bank_unavailable"}},
                        {"recipient_match_basis": {"other_recipient": "bank_qualified_identifier"}},
                        {"reporter_is_victim": True, "reporter_app_ids": ["A"]}):
            self.check_guard(self.case({"reports": [{**report, **changes}], "transfers": [self.transfer]}), ["reports:TB1"])

    def test_report_only_alert_accepts_verified_report(self):   # cảnh báo không có dấu hiệu kỹ thuật, chỉ từ tin báo
        report = {"record_id": "reports:TB1", "report_id": "TB1", "source": {"table": "reports", "id": "TB1"},
                  "verification_status": "verified", "verdict": "scam",
                  "recipient_match_basis": {"recipient_1": "bank_qualified_identifier"}}
        alert = {**self.alert, "signals_on": [], "n_reports": 1}
        case = self.case({"reports": [report], "transfers": [self.transfer]})
        self.check_guard(case, ["reports:TB1"], alert=alert, allowed=True)
        self.check_guard(case, ["apps:A"], alert=alert)

    def test_legacy_members_also_require_source_proof(self):
        case = self.case({})
        case["application_assessments"] = []
        self.check_guard(case, ["apps:A"])


if __name__ == "__main__":
    unittest.main()
