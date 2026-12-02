"""Offline diagnosis of the frozen 2026-12-02 corpus and current indicator contract.

These tests document a current capability gap; they do not call a model or
change the frozen corpus. Revisit them when unscoped identifiers are supported.
"""
import json
import unittest
from pathlib import Path

from app.ai.shield.indicators import validate_report
from app.ai.shield.schemas import Indicator, ReportAnalysis
from app.backend.knowledge.reports import report_view


CORPUS = Path(__file__).resolve().parents[1] / "eval/corpora/shield_frozen_20261202.json"


def analysis(indicator):
    return ReportAnalysis(verdict="scam", confidence=.8, reporter_is_victim=False,
                          reasons=["Offline contract diagnostic"], advice="Keep source evidence",
                          indicators=[indicator])


class ShieldFrozenContractDiagnosisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.targets = [row for row in json.loads(CORPUS.read_text(encoding="utf-8")) if row.get("account")]

    def test_all_frozen_targets_are_rejected_without_a_source_bank_or_supported_wallet_phone(self):
        self.assertEqual(len(self.targets), 13)
        for row in self.targets:
            self.assertIn(row["account"], row["text"])
            for kind in ("bank_account", "wallet", "phone"):
                with self.subTest(case_id=row["case_id"], kind=kind):
                    candidate = analysis(Indicator(kind=kind, raw=row["account"], bank=None))
                    with self.assertRaises(ValueError):
                        validate_report(candidate, row["text"])

    def test_adding_an_absent_bank_is_rejected_instead_of_inventing_a_match(self):
        for row in self.targets:
            with self.subTest(case_id=row["case_id"]):
                candidate = analysis(Indicator(kind="bank_account", raw=row["account"], bank="ACB"))
                with self.assertRaises(ValueError):
                    validate_report(candidate, row["text"])

    def test_same_digits_are_preserved_when_bank_is_explicit_in_a_separate_control_text(self):
        # The control is an in-memory example, never a modification of the
        # frozen corpus. It isolates the bank qualification requirement.
        number = self.targets[0]["account"]
        control_text = f"Chuyển vào tài khoản {number} ACB."
        candidate = analysis(Indicator(kind="bank_account", raw=number, bank="ACB"))
        validate_report(candidate, control_text)
        view = report_view(candidate)
        self.assertEqual(view["indicators"]["accounts"], [number])
        self.assertEqual(view["canonical_indicators"], ["account:bank:ACB:" + number])
        self.assertEqual(view["analysis"]["indicators"][0]["raw"], number)


if __name__ == "__main__":
    unittest.main()
