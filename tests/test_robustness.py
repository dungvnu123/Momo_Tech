# path: tests/test_robustness.py
import re
import unittest
from pathlib import Path

from app.backend.evidence import robustness as R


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



class IndependentRefTests(unittest.TestCase):
    def test_application_records_and_tied_relations_are_not_independent(self):
        refs = ["apps:A", "application_relation:shared_device:A:B", "transfers:CK1"]
        self.assertEqual(R.independent_refs(refs, ["ip", "device"]), ["transfers:CK1"])
        self.assertEqual(R.independent_refs(refs, ["ip"]), ["application_relation:shared_device:A:B", "transfers:CK1"])


if __name__ == "__main__":
    unittest.main()
