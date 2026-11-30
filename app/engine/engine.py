from collections import defaultdict
from datetime import datetime
from difflib import SequenceMatcher
from app.backend import mock_ai as ai
from .titles import _title

SEV_W = {"khan": 3, "cao": 2, "tb": 1}


def at_stake(apps, ts):
    """Tiền còn chặn kịp: tổng khoản vay của hồ sơ CHƯA giải ngân tại ts (chưa duyệt, hoặc đã duyệt mà chưa giải ngân)."""
    return sum(int(a.get("amount") or 0) for a in apps
               if (not a.get("decided_at") or a["decided_at"] > ts)
               or (a.get("decision") == "APPROVED" and (a.get("disbursed_at") or "9") > ts))
# Người nhận "công cộng" (trường, chủ trọ, cửa hàng trả góp): nhận tiền từ nhiều người không liên quan, đều đặn nhiều tuần.
# Tài khoản gom của đường dây thì ngược lại: vài người gửi, dồn trong vài ngày–2 tuần, ngay sau giải ngân.
# Chỉ dùng dữ liệu TỚI thời điểm giao dịch (không nhìn trước). ponytail: ngưỡng cố định, hiệu chỉnh khi có dữ liệu thật.
PAYEE_MIN_SENDERS, PAYEE_MIN_DAYS = 5, 14


class Engine:
    def __init__(self):
        self.uf, self.members, self.reports = ({}, defaultdict(set), defaultdict(set))
        self.apps, self.by_wallet = ({}, {})
        self.sig = defaultdict(set)
        self.key_count, self.key_first = (defaultdict(int), {})
        self.out2h = defaultdict(int)
        self.reported = defaultdict(int)
        self.cid, self.next_cid, self.last_sig = ({}, 1, {})
        self.alerts = []
        self.paid = defaultdict(set)
        self.payee_senders, self.payee_first = defaultdict(set), {}
        self.ref_device = defaultdict(list)   # (SĐT tham chiếu, thiết bị) → [(app_id, họ)]
        self.home_ip = defaultdict(list)   # IP nhà riêng → [(giờ nộp, app_id, thiết bị, họ)] trong 1 giờ gần nhất
        self.new_wallet_ids = defaultdict(list)   # thiết bị → [(app_id, CCCD, ngày sinh, tên không dấu)] của ví mới mở

    def find(self, x):
        self.uf.setdefault(x, x)
        while self.uf[x] != x:
            self.uf[x] = self.uf[self.uf[x]]
            x = self.uf[x]
        return x

    def union(self, a, b):
        ra, rb = (self.find(a), self.find(b))
        if ra == rb:
            return ra
        if len(self.members[ra]) + len(self.reports[ra]) < len(self.members[rb]) + len(
            self.reports[rb]
        ):
            ra, rb = (rb, ra)
        self.uf[rb] = ra
        self.members[ra] |= self.members.pop(rb, set())
        self.reports[ra] |= self.reports.pop(rb, set())
        ca, cb = (self.cid.pop(ra, None), self.cid.pop(rb, None))
        keep = min((c for c in (ca, cb) if c), default=None)
        if keep:
            self.cid[ra] = keep
        return ra

    def _key(self, app_id, key, kind_sig):
        self.key_count[key] += 1
        if self.key_count[key] == 1:
            self.key_first[key] = app_id
        else:
            self.sig[app_id].add(kind_sig)
            self.sig[self.key_first[key]].add(kind_sig)
        return self.union("A:" + app_id, key)

    def apply(self, a, ts):
        x = a["app_id"]
        self.apps[x] = a
        self.by_wallet[a["phone"]] = x
        self.members[self.find("A:" + x)].add(x)
        if a["ip_type"] in ("vpn", "datacenter"):
            self.sig[x].add("ip_vpn_dc")
        if int(a["sim_age_days"]) < 30:
            self.sig[x].add("sim_new")
        if a["is_emulator"] == "True":
            self.sig[x].add("emulator")
        if (
            int(a["device_first_seen_hours"]) < 24
            or a["is_rooted_or_hooked"] == "True"
            or float(a["liveness_score"]) < 0.85
            or (int(a["ekyc_attempts"]) >= 3)
        ):
            self.sig[x].add("ekyc")
        root = self._key(x, "dev:" + a["device_id"], "device_shared")
        root = self._key(x, "ref:" + a["ref1_phone"], "ref_shared")
        root = self._key(x, "ref:" + a["ref2_phone"], "ref_shared")
        if a["ip_type"] in ("vpn", "datacenter"):
            root = self._key(x, "ip:" + a["ip"].rsplit(".", 1)[0], "ip_block")
        if int(a["sim_age_days"]) < 30:
            root = self._key(x, "sim:" + a["phone"][:8], "sim_block")
        root = self._home_ip_burst(a) or root
        self._early_cluster_signals(a)
        self._single_app_risk(a, ts)
        return self.evaluate(root, ts, "apply")

    def _home_ip_burst(self, a):
        """Kiểu đường dây KHÔNG có trong bộ sinh dữ liệu (thử OOD): ≥ 4 máy khác nhau, ≥ 3 họ khác nhau nộp từ CÙNG 1 IP nhà
        riêng trong 1 giờ (tổ chức gom người đi vay tại một điểm). Chỉ là 1 tín hiệu yếu — cần thêm tín hiệu khác mới thành
        cảnh báo, vì gia đình/nhà trọ thật cũng chung IP. IP di động bỏ qua (CGNAT: hàng nghìn thuê bao chung IP).
        ponytail: ngưỡng 4 máy/3 họ/1 giờ chưa hiệu chỉnh được — dữ liệu mô phỏng không có IP nhà riêng dùng chung."""
        if a["ip_type"] != "residential":
            return None
        t = datetime.fromisoformat(a["applied_at"])
        recent = [r for r in self.home_ip[a["ip"]] if (t - r[0]).total_seconds() <= 3600]
        recent.append((t, a["app_id"], a["device_id"], ai.plain(a["full_name"]).split()[0].lower() if a["full_name"].strip() else ""))
        self.home_ip[a["ip"]] = recent
        if len({r[2] for r in recent}) < 4 or len({r[3] for r in recent}) < 3:
            return None
        root = None
        for _, y, _, _ in recent:
            self.sig[y].add("home_ip_burst")
            root = self.union("A:" + y, "home:" + a["ip"])
        return root

    def _early_cluster_signals(self, a):
        """Tín hiệu cụm từ HỒ SƠ THỨ 2 thay vì chờ đủ 5 (ngưỡng 5 để tránh gia đình/ký túc xá):
        • người lạ (khác họ) dùng chung CẢ SĐT tham chiếu LẪN thiết bị — gia đình chung tham chiếu nhưng cùng họ/không chung máy;
        • cùng thiết bị, ví mới mở ≤ 14 ngày, CCCD KHÁC nhưng trùng ngày sinh VÀ tên gần giống (viết lệch) — 1 người dựng nhiều
          danh tính. "hoặc" thì bắt nhầm anh chị em tên gần giống dùng chung máy (đo trên bộ chấm chéo).
        Đo trên 200k hồ sơ mô phỏng: chỉ trúng hồ sơ gian lận (B 13/15, C 7/7). ponytail: ngưỡng cố định, hiệu chỉnh với dữ liệu thật."""
        x, surname = a["app_id"], ai.plain(a["full_name"]).split()[0].lower() if a["full_name"].strip() else ""
        for ref in {a["ref1_phone"], a["ref2_phone"]}:
            group = self.ref_device[(ref, a["device_id"])]
            strangers = [y for y, s in group if s != surname]
            if strangers:
                for y in [x, *strangers]:
                    self.sig[y].add("ref_device_strangers")
            group.append((x, surname))
        if int(a["wallet_age_days"]) <= 14:
            name = ai.plain(a["full_name"]).lower()
            seen = self.new_wallet_ids[a["device_id"]]
            same_person = [y for y, cccd, dob, other in seen
                           if cccd != a["cccd"] and dob == a["dob"] and SequenceMatcher(None, name, other).ratio() >= 0.7]
            for y in ([x, *same_person] if same_person else []):
                self.sig[y].add("identity_reuse")
            seen.append((x, a["cccd"], a["dob"], name))

    def _single_app_risk(self, a, ts):
        """Cảnh báo NGAY hồ sơ đầu tiên của trại SIM/VPN — không chờ hồ sơ thứ 2 để thành "cụm" (đường dây D nộp 1 hồ sơ/ngày
        → cảnh báo cụm muộn 1 ngày). ≥ 4/5 tín hiệu kỹ thuật mạnh cùng lúc; đo trên 200k hồ sơ mô phỏng: chỉ trúng hồ sơ gian lận.
        Chỉ ĐỀ NGHỊ tạm dừng giải ngân + xác minh, không kết luận. Dùng dữ liệu lúc nộp (không dùng trạng thái sau đó).
        ponytail: ngưỡng cố định 4/5, hiệu chỉnh lại khi có dữ liệu thật (người dùng VPN ban đêm + SIM mới vẫn có thể là khách thật)."""
        tech = [label for label, on in (
            ("IP VPN/datacenter", a["ip_type"] in ("vpn", "datacenter")), ("máy giả lập", a["is_emulator"] == "True"),
            ("SIM < 7 ngày", int(a["sim_age_days"]) < 7), ("nộp lúc 0–5h", int(a["applied_at"][11:13]) < 6),
            ("điền đơn < 90 giây", int(a["fill_time_sec"]) < 90)) if on]
        takeover = (int(a["device_first_seen_hours"]) < 24 and int(a["wallet_age_days"]) > 180 and int(a["applied_at"][11:13]) < 6
                    and (a["is_rooted_or_hooked"] == "True" or float(a["liveness_score"]) < 0.85 or int(a["ekyc_attempts"]) >= 3))
        if takeover:   # ví cũ sạch + máy lạ vừa gắn + eKYC bất thường + nửa đêm = dấu hiệu chiếm ví (đo: 6/6 vụ, 0 nhầm)
            self._emit({"kind": "application", "ts": ts, "cid": None, "app_ids": [a["app_id"]], "transfer_id": None,
                        "title": f"Hồ sơ {a['app_id']}: nghi bị chiếm ví — ví cũ {a['wallet_age_days']} ngày, máy mới gắn "
                                 f"{a['device_first_seen_hours']} giờ, eKYC bất thường, nộp lúc {a['applied_at'][11:16]}",
                        "severity": "khan", "confidence": 0.75, "signals": ["account_takeover"], "size": 1, "n_pending": 1,
                        "n_reports": 0, "suspected_type": "account_takeover_single",
                        "reason": "Tạm dừng giải ngân, liên hệ chủ ví qua kênh đã đăng ký — chủ ví có thể là NẠN NHÂN, không đòi nợ chủ ví."})
            return
        if len(tech) < 4:
            return
        self._emit({"kind": "application", "ts": ts, "cid": None, "app_ids": [a["app_id"]], "transfer_id": None,
                    "title": f"Hồ sơ {a['app_id']}: tổ hợp kỹ thuật rủi ro cao — {', '.join(tech)}",
                    "severity": "cao", "confidence": 0.7, "signals": ["tech_combo"], "size": 1, "n_pending": 1, "n_reports": 0,
                    "suspected_type": "tech_risk_single",
                    "reason": "Đề nghị tạm dừng giải ngân và xác minh trước — chưa phải kết luận gian lận."})

    def transfer(self, t, ts):
        x = self.by_wallet.get(t["from_wallet"])
        if not x:
            return None
        a = self.apps[x]
        m = (
            datetime.fromisoformat(t["created_at"]) - datetime.fromisoformat(a["disbursed_at"])
        ).total_seconds() / 60
        amt, stranger = (int(t["amount"]), t["to_name"] != ai.plain(a["full_name"]).upper())
        ctx = {
            "amount": amt,
            "loan_amount": int(a["amount"]),
            "minutes_after_disbursal": round(m),
            "to_name_matches_borrower": not stranger,
            "recipient_in_contacts": t["recipient_in_contacts"] == "True",
            "contact_saved_minutes_ago": int(t["contact_saved_minutes_ago"])
            if t["contact_saved_minutes_ago"]
            else None,
            "prior_transfers_to_recipient": int(t["prior_transfers_to_recipient"]),
            "simo_flag": t["simo_flag"] == "True",
            "to_wallet_age_days": t["to_wallet_age_days"],
            "note": t["note"],
            "times_reported": self.reported.get(t["to_id"], 0),
        }
        chk = ai.check_transfer(ctx)
        if chk["decision"] == "hold":
            self._emit(
                {
                    "kind": "transfer",
                    "ts": ts,
                    "cid": None,
                    "app_ids": [x],
                    "transfer_id": t["transfer_id"],
                    "title": f"Đánh dấu rủi ro cao: giao dịch {amt:,} đ của {x} — {(chk['reasons'][0] if chk['reasons'] else '')}".replace(
                        ",", "."
                    ),
                    "severity": "khan",
                    "confidence": 0.8 if ctx["simo_flag"] or ctx["times_reported"] else 0.6,
                    "signals": ["simo"] if ctx["simo_flag"] else ["fast_out_stranger"],
                    "size": 1,
                    "n_pending": 0,
                    "n_reports": ctx["times_reported"],
                    "suspected_type": "transfer_hold",
                    "reason": "; ".join(chk["reasons"]),
                }
            )
        if t["simo_flag"] == "True":
            self.sig[x].add("simo")
        if m <= 120 and stranger:
            self.out2h[x] += amt
            if self.out2h[x] >= 0.8 * int(a["amount"]):
                self.sig[x].add("fast_out_stranger")
        root = self.find("A:" + x)
        rcv, now = t["to_id"], datetime.fromisoformat(t["created_at"])
        public_payee = (len(self.payee_senders[rcv] - {x}) >= PAYEE_MIN_SENDERS
                        and (now - self.payee_first.get(rcv, now)).days >= PAYEE_MIN_DAYS)
        self.payee_senders[rcv].add(x)
        self.payee_first.setdefault(rcv, now)
        if (
            not public_payee   # trả học phí / tiền phòng cho cùng 1 nơi không nối những người vay lạ với nhau
            and m <= 120
            and stranger
            and (t["to_id"] not in self.by_wallet)
            and (t["to_is_merchant"] != "True")
            and (amt >= 0.3 * int(a["amount"]))
            and (t["prior_transfers_to_recipient"] == "0")
        ):
            root = self._key(x, "rcv:" + t["to_id"], "shared_recipient")
            if t["to_wallet_opened_device"]:
                root = self._key(x, "odev:" + t["to_wallet_opened_device"], "recipient_wallet_farm")
        return self.evaluate(root, ts, "transfer")

    def repayment(self, r, ts):
        self.paid[r["app_id"]].add(int(r["term_no"]))
        return None

    def due_check(self, app_id, ts):
        """Hậu kiểm: đến hạn kỳ 1 + 10 ngày mà chưa trả → tín hiệu 'fpd'. Đứng riêng chỉ là rủi ro tín dụng (không cảnh báo);
        nằm trong cụm có quan hệ thì làm cụm nặng thêm."""
        if 1 in self.paid[app_id] or app_id not in self.apps:
            return None
        self.sig[app_id].add("fpd")
        return self.evaluate(self.find("A:" + app_id), ts, "fpd")

    def report(self, r, analysis, ts):
        if analysis["verdict"] == "safe":
            return None
        node = "R:" + r["report_id"]
        root = self.find(node)
        self.reports[root].add(r["report_id"])
        for acc in analysis["indicators"]["accounts"] + analysis["indicators"]["phones"]:
            self.reported[acc] += 1
            root = self.union(node, "rcv:" + acc)
            root = self.union(node, "hot:" + acc)
        if r["reporter_phone"] in self.by_wallet:
            root = self.union(node, "A:" + self.by_wallet[r["reporter_phone"]])
        return self.evaluate(root, ts, "report")

    def evaluate(self, root, ts, cause):
        ids = self.members.get(root, set())
        reps = self.reports.get(root, set())
        if len(ids) < 2 and (not (reps and ids)):
            return None
        cnt = defaultdict(int)
        for x in ids:
            for k in self.sig[x]:
                cnt[k] += 1
        n = len(ids)
        signals = {
            "ref_hub": cnt["ref_shared"] >= 5 or cnt["ref_device_strangers"] >= 2,
            "device_hub": cnt["device_shared"] >= 5 or cnt["identity_reuse"] >= 2,
            "ip_block": cnt["ip_block"] >= 2,
            "home_ip_burst": cnt["home_ip_burst"] >= 4,
            "sim_block": cnt["sim_block"] >= 2,
            "emulator": cnt["emulator"] >= 2,
            "ekyc": cnt["ekyc"] >= max(2, n // 2),
            "fast_out_stranger": cnt["fast_out_stranger"] >= 1,
            "shared_recipient": cnt["shared_recipient"] >= 2,
            "simo": cnt["simo"] >= 1,
            "fpd_cluster": cnt["fpd"] >= 2,
        }
        n_pending = sum(
            (
                1
                for x in ids
                if (not self.apps[x]["decided_at"] or self.apps[x]["decided_at"] > ts)
                or (self.apps[x]["decision"] == "APPROVED" and self.apps[x]["disbursed_at"] > ts)
            )
        )
        summary = {
            "cluster_id": None,
            "size": n,
            "signals": signals,
            "n_reports": len(reps),
            "n_pending": n_pending,
        }
        tri = ai.triage_clusters([summary])[0]
        if tri["decision"] != "investigate":
            return None
        on = tuple(sorted((k for k, v in signals.items() if v)))
        state = (on, len(reps), n, n_pending)
        if root not in self.cid:
            self.cid[root] = f"C{self.next_cid:05d}"
            self.next_cid += 1
        cid = self.cid[root]
        prev = self.last_sig.get(cid)
        if prev == state:
            return None
        self.last_sig[cid] = state
        new = [k for k in on if not prev or k not in prev[0]]
        sev = (
            "khan"
            if n_pending
            and (
                reps
                or signals["shared_recipient"]
                or signals["simo"]
                or signals["ref_hub"]
                or signals["device_hub"]
                or signals["fpd_cluster"]
            )
            else "cao"
            if reps or len(on) >= 3 or signals["shared_recipient"]
            else "tb"
        )
        self._emit(
            {
                "kind": "cluster",
                "ts": ts,
                "cid": cid,
                "app_ids": sorted(ids),
                "transfer_id": None,
                "title": _title(cause, new, n, len(reps), prev, signals),
                "severity": sev,
                "confidence": tri["confidence"],
                "signals": list(on),
                "size": n,
                "n_pending": n_pending,
                "n_reports": len(reps),
                "suspected_type": tri["suspected_type"],
                "reason": tri["reason"],
            }
        )
        return cid

    def _emit(self, al):
        al["alert_id"] = f"AL{len(self.alerts) + 1:06d}"
        al["day"] = al["ts"][:10]
        al["priority"] = round(
            SEV_W[al["severity"]] * 10
            + al["confidence"] * 10
            + min(al["size"], 10)
            + min(at_stake([self.apps[x] for x in al["app_ids"] if x in self.apps], al["ts"]) / 2_000_000, 20),
            2,
        )
        self.alerts.append(al)
