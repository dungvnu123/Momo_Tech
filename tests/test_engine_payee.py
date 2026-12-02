# path: tests/test_engine_payee.py
"""Người nhận công cộng (trường/chủ trọ) không nối những người vay lạ thành cụm; tài khoản gom của đường dây thì vẫn nối."""
import unittest
from datetime import datetime, timedelta

from app.engine.engine import Engine, PAYEE_MIN_DAYS, PAYEE_MIN_SENDERS

T0 = datetime(2026, 9, 1, 8)


def app(i, when):
    return {"app_id": f"HS{i}", "phone": f"09{i:08d}", "full_name": f"KHACH {i}", "amount": "5000000", "ip_type": "residential",
            "ip": f"10.0.{i}.1", "sim_age_days": "900", "is_emulator": "False", "device_first_seen_hours": "900",
            "is_rooted_or_hooked": "False", "liveness_score": "0.99", "ekyc_attempts": "1", "device_id": f"dev-{i}",
            "ref1_phone": f"07{i:08d}", "ref2_phone": f"08{i:08d}", "disbursed_at": when.isoformat(), "applied_at": when.isoformat(),
            "status": "DISBURSED", "decided_at": when.isoformat(), "decision": "APPROVED", "term_months": "6",
            "purpose": "", "cccd": "", "dob": "1990-01-01", "address": "", "fill_time_sec": "300", "wallet_age_days": "900"}


def pay(engine, i, when, to_id):
    a = engine.apps[f"HS{i}"]
    t = {"from_wallet": a["phone"], "to_id": to_id, "to_name": "NGUOI NHAN", "amount": "4500000", "created_at": when.isoformat(),
         "recipient_in_contacts": "False", "contact_saved_minutes_ago": "", "prior_transfers_to_recipient": "0", "simo_flag": "False",
         "to_wallet_age_days": "", "note": "", "to_is_merchant": "False", "to_wallet_opened_device": "", "transfer_id": f"CK{i}"}
    engine.transfer(t, when.isoformat())


class PublicPayeeTests(unittest.TestCase):
    def linked(self, engine, a, b):
        return engine.find("A:" + a) == engine.find("A:" + b)

    def test_inconclusive_report_does_not_add_recipient_risk_or_graph_links(self):
        engine = Engine()
        reporter = {"report_id": "R1", "reporter_phone": "0000000000"}
        indicators = {"accounts": ["000000000987"], "phones": []}
        engine.report(reporter, {"verdict": "inconclusive", "indicators": indicators}, T0.isoformat())
        self.assertFalse(engine.reported)
        self.assertFalse(engine.uf)
        engine.report(reporter, {"verdict": "suspicious", "indicators": indicators}, T0.isoformat())
        self.assertEqual(engine.reported["000000000987"], 1)

    def test_established_payee_does_not_link_but_new_collector_does(self):
        e = Engine()
        for i in range(PAYEE_MIN_SENDERS + 2):   # trường nhận học phí đều đặn nhiều tuần
            when = T0 + timedelta(days=i * 4)
            e.apply(app(i, when), when.isoformat())
            pay(e, i, when + timedelta(minutes=30), "TRUONG")
        late = T0 + timedelta(days=PAYEE_MIN_DAYS + 30)
        for i in (100, 101):
            e.apply(app(i, late), late.isoformat())
            pay(e, i, late + timedelta(minutes=30), "TRUONG")
        self.assertFalse(self.linked(e, "HS100", "HS101"))   # đã là nơi nhận công cộng → không nối người lạ
        for i in (200, 201):   # tài khoản gom mới: 2 hồ sơ dồn tiền vay ngay sau giải ngân
            e.apply(app(i, late), late.isoformat())
            pay(e, i, late + timedelta(minutes=10), "GOM")
        self.assertTrue(self.linked(e, "HS200", "HS201"))


if __name__ == "__main__":
    unittest.main()


class SingleApplicationRiskTests(unittest.TestCase):
    def test_tech_combo_alerts_on_first_application_only_when_4_of_5(self):
        e = Engine()
        farm = {**app(1, T0), "ip_type": "vpn", "is_emulator": "True", "sim_age_days": "2",
                "applied_at": "2026-10-03T03:08:12", "fill_time_sec": "60"}
        e.apply(farm, farm["applied_at"])
        self.assertEqual([a["kind"] for a in e.alerts], ["application"])   # cảnh báo ngay hồ sơ đầu, không chờ cụm
        night_vpn_user = {**app(2, T0), "ip_type": "vpn", "applied_at": "2026-10-03T02:00:00", "sim_age_days": "400"}
        e.apply(night_vpn_user, night_vpn_user["applied_at"])   # chỉ 2/5 tín hiệu → không cảnh báo
        self.assertEqual(len(e.alerts), 1)


class EarlyRingTests(unittest.TestCase):
    """Cảnh báo từ hồ sơ thứ 2 (hoặc thứ 1) thay vì chờ đủ 5 — không bắt nhầm gia đình."""

    def test_strangers_sharing_reference_and_device_from_second_application(self):
        e = Engine()
        for i, name in ((1, "NGUYEN VAN A"), (2, "TRAN THI B")):
            e.apply({**app(i, T0), "full_name": name, "ref1_phone": "0854650086", "device_id": "dev-shared"}, T0.isoformat())
        self.assertTrue(any(a["signals"] for a in e.alerts if a["kind"] == "cluster" and "ref_hub" in a["signals"]))

    def test_one_person_many_identities_but_not_siblings(self):
        e = Engine()
        base = {"device_id": "dev-x", "wallet_age_days": "3", "dob": "1975-07-08"}
        e.apply({**app(1, T0), **base, "full_name": "Nguyễn Văn Việt", "cccd": "001"}, T0.isoformat())
        e.apply({**app(2, T0), **base, "full_name": "Ng V. Viet", "cccd": "002"}, T0.isoformat())
        self.assertIn("identity_reuse", e.sig["HS1"])
        sib = Engine()   # anh em: chung máy, ví mới, tên gần giống nhưng KHÁC ngày sinh → không phải 1 người
        sib.apply({**app(3, T0), **base, "full_name": "Nguyen Van An", "cccd": "003"}, T0.isoformat())
        sib.apply({**app(4, T0), **base, "full_name": "Nguyen Van Anh", "cccd": "004", "dob": "1979-01-01"}, T0.isoformat())
        self.assertNotIn("identity_reuse", sib.sig["HS3"])

    def test_account_takeover_alerts_on_first_application(self):
        e = Engine()
        ato = {**app(5, T0), "device_first_seen_hours": "2", "wallet_age_days": "900", "applied_at": "2026-10-15T01:32:02",
               "is_rooted_or_hooked": "True"}
        e.apply(ato, ato["applied_at"])
        self.assertEqual([a["suspected_type"] for a in e.alerts], ["account_takeover_single"])
