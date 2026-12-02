# path: app/backend/evidence/robustness.py
"""Kiểm tra giả thuyết: bỏ thử một nhóm dấu hiệu trên BẢN SAO rồi chạy lại đúng luật sàng lọc cụm.

Hàm thuần, không ghi dữ liệu, không gọi AI. Cảnh báo gốc, kết luận gốc giữ nguyên.
"Mong manh" = bỏ một nhóm dấu hiệu là hết căn cứ điều tra; không có nghĩa là vô hại (đường dây thật cũng có thể mong manh),
chỉ là cần xác minh thêm trước khi xử lý khách.
"""
import json
from pathlib import Path

from ..mock_ai import triage_clusters

# Nhóm dấu hiệu nhân viên có thể "bỏ thử": cờ tín hiệu (alerts.signals, sinh ở engine.evaluate) + loại liên kết trên đồ thị cảnh báo.
# Tin báo không nằm ở đây: tin báo là bằng chứng trực tiếp, không phải trùng hợp.
FAMILIES = {
    "ip": {"signals": {"ip_block", "home_ip_burst"}, "links": {"ip"}},
    "device": {"signals": {"device_hub"}, "links": {"dev"}},
    "reference": {"signals": {"ref_hub"}, "links": {"ref"}},
    "recipient": {"signals": {"shared_recipient"}, "links": {"rcv"}},
    "cashout": {"signals": {"fast_out_stranger"}, "links": set()},
    "sim": {"signals": {"sim_block"}, "links": {"sim"}},
    "ekyc": {"signals": {"ekyc"}, "links": set()},
    "emulator": {"signals": {"emulator"}, "links": set()},
    "repayment": {"signals": {"fpd_cluster"}, "links": set()},
    "simo": {"signals": {"simo"}, "links": set()},
}
LINK_LABELS = {"dev": "Thiết bị", "ref": "SĐT tham chiếu", "ip": "Dải IP", "sim": "Lô SIM", "rcv": "Nơi nhận tiền"}
CATALOG = json.loads((Path(__file__).parent / "prompts" / "benign_explanations.json").read_text(encoding="utf-8"))


def family_of(signal):
    return next((name for name, f in FAMILIES.items() if signal in f["signals"]), None)


def present_families(signals):
    return [name for name in FAMILIES if FAMILIES[name]["signals"] & set(signals)]


def triage(signals, n_reports):
    """Đúng luật sàng lọc đang sinh cảnh báo — không chép lại luật."""
    return triage_clusters([{"cluster_id": None, "signals": {s: True for s in signals}, "n_reports": n_reports or 0}])[0]


def drop_signals(signals, n_reports, family):
    removed = [s for s in signals if s in FAMILIES[family]["signals"]]
    remaining = [s for s in signals if s not in FAMILIES[family]["signals"]]
    return {"before": triage(signals, n_reports), "after": triage(remaining, n_reports), "removed": removed, "remaining": remaining}


def robustness(signals, n_reports):
    """Bỏ lần lượt từng nhóm dấu hiệu đang có, chấm trên DẤU HIỆU thôi: tin báo cũng cần xác minh nên không tự làm cảnh báo
    thành "vững" — chỉ báo kèm số tin báo để nhân viên biết còn nguồn đó."""
    rows = [{"family": name, "label": CATALOG[name]["label"],
             "decision_after": drop_signals(signals, 0, name)["after"]["decision"]}
            for name in present_families(signals)]
    base = triage(signals, 0)["decision"]
    critical = [r["family"] for r in rows if base == "investigate" and r["decision_after"] != "investigate"]
    return {"label": "fragile" if critical or base != "investigate" else "solid", "critical": critical,
            "families": rows, "n_reports": n_reports or 0}


def _groups(app_ids, keys, drop_links):
    parent = {x: x for x in app_ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    links = {}
    for (kind, value), members in keys.items():
        inside = sorted(set(members) & set(app_ids))
        if kind in drop_links or kind not in LINK_LABELS or len(inside) < 2:
            continue
        for m in inside[1:]:
            parent[find(m)] = find(inside[0])
        links.setdefault(kind, []).append(inside)
    groups = {}
    for x in app_ids:
        groups.setdefault(find(x), []).append(x)
    out = []
    for members in groups.values():
        kinds = sorted({LINK_LABELS[k] for k, sets in links.items() for s in sets if set(s) & set(members)})
        out.append({"app_ids": sorted(members), "links": kinds})
    return sorted(out, key=lambda g: (-len(g["app_ids"]), g["app_ids"]))


def what_if(signals, n_reports, app_ids, keys, family):
    """Kết quả trước/sau khi bỏ thử một nhóm dấu hiệu, kèm nhóm hồ sơ còn dính nhau nhờ bằng chứng độc lập."""
    if family not in FAMILIES:
        raise ValueError(family)
    result = drop_signals(signals, n_reports, family)
    before = _groups(app_ids, keys, set())
    after = _groups(app_ids, keys, FAMILIES[family]["links"])
    linked_before = {x for g in before if len(g["app_ids"]) > 1 for x in g["app_ids"]}
    detached = sorted(x for g in after if len(g["app_ids"]) == 1 for x in g["app_ids"] if x in linked_before)
    return {
        "family": family,
        "label": CATALOG[family]["label"],
        "benign": CATALOG[family]["benign"],
        "questions": CATALOG[family]["questions"],
        "before": {"decision": result["before"]["decision"], "signals": signals, "reason": result["before"]["reason"]},
        "after": {"decision": result["after"]["decision"], "signals": result["remaining"], "reason": result["after"]["reason"]},
        "removed_signals": result["removed"],
        "groups_after": [g for g in after if len(g["app_ids"]) > 1],
        "detached": detached,
        "n_reports": n_reports or 0,
    }


# Mã bằng chứng gắn với nhóm dấu hiệu: hồ sơ ("apps:") chứa IP/eKYC/SIM nên không tính là độc lập khi cảnh báo mong manh.
_TIED_RELATIONS = {"device": "application_relation:shared_device:", "reference": "application_relation:shared_reference:"}


def independent_refs(refs, critical):
    """Mã bằng chứng không phụ thuộc nhóm dấu hiệu then chốt (giao dịch, tin báo, liên kết khác…)."""
    tied = ("apps:",) + tuple(_TIED_RELATIONS[f] for f in critical if f in _TIED_RELATIONS)
    return [r for r in refs if not r.startswith(tied)]
