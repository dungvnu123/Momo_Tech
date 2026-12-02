# path: app/backend/evidence/robustness.py
"""Kiểm tra giả thuyết: bỏ thử một nhóm dấu hiệu trên BẢN SAO rồi chạy lại đúng luật sàng lọc cụm.

Hàm thuần, không ghi dữ liệu, không gọi AI. Cảnh báo gốc, kết luận gốc giữ nguyên.
"Mong manh" = bỏ một nhóm dấu hiệu là hết căn cứ điều tra; không có nghĩa là vô hại (đường dây thật cũng có thể mong manh),
chỉ là cần xác minh thêm trước khi xử lý khách.
"""
import json
from math import isfinite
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


def _groups(app_ids, keys, drop_links, reported=None):
    # Keep the intermediate nodes: one report may connect several recipients,
    # or a reporter directly to another recipient. Projecting only each key's
    # members loses those paths and can incorrectly detach an application.
    apps = {x: ("app", x) for x in app_ids}
    parent = {node: node for node in apps.values()}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent.setdefault(a, a)
        parent.setdefault(b, b)
        parent[find(a)] = find(b)

    links, targets = [], dict(apps)
    report_targets = {target for destinations in (reported or {}).values() for target in destinations}
    for (kind, value), members in keys.items():
        if kind not in LINK_LABELS:
            continue
        node = ("link", kind, value)
        targets[f"{kind}:{value}"] = node
        parent.setdefault(node, node)
        inside = sorted(set(members) & apps.keys())
        if kind not in drop_links and inside:
            for member in inside:
                union(apps[member], node)
            if len(inside) > 1 or f"{kind}:{value}" in report_targets:
                links.append((LINK_LABELS[kind], node))
    for report_id, destinations in (reported or {}).items():
        node = ("report", report_id)
        valid = [targets[target] for target in destinations if target in targets]
        if valid:
            for target in valid:
                union(node, target)
            links.append(("Tin báo", node))
    groups = {}
    for identifier, node in apps.items():
        groups.setdefault(find(node), []).append(identifier)
    out = []
    for root, members in groups.items():
        kinds = sorted({label for label, node in links if find(node) == root})
        out.append({"app_ids": sorted(members), "links": kinds})
    return sorted(out, key=lambda g: (-len(g["app_ids"]), g["app_ids"]))


def what_if(signals, n_reports, app_ids, keys, family, reported=None):
    """Kết quả trước/sau khi bỏ thử một nhóm dấu hiệu, kèm nhóm hồ sơ còn dính nhau nhờ bằng chứng độc lập."""
    if family not in FAMILIES:
        raise ValueError(family)
    result = drop_signals(signals, n_reports, family)
    before = _groups(app_ids, keys, set(), reported)
    after = _groups(app_ids, keys, FAMILIES[family]["links"], reported)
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


def _review_records(case):
    """Read source observations from this saved version, never infer them from an ID.

    Derived technical/credit snapshots and unsupported tools deliberately do not
    qualify: they can repeat the very signal being tested. Missing provenance
    requires more information instead of assuming independence.
    """
    records = []
    for step in case.get("tool_steps", []):
        result = step.get("result", {})
        if not result.get("ok"):
            continue
        data, name = result.get("data", {}), step.get("name")
        if name in {"read_case_snapshot", "cluster_money_flow", "money_flow", "get_transfer"}:
            rows = list(data.get("transfers", []))
            if data.get("transfer"):
                rows.append(data["transfer"])
            records.extend(("transfer", row) for row in rows)
        if name == "related_applications":
            records.extend(("relation", row) for row in data.get("application_relations", []))
        if name in {"read_case_snapshot", "cluster_money_flow", "reports_mentioning"}:
            records.extend(("report", row) for row in data.get("reports", []))
    return [(kind, row) for kind, row in records if isinstance(row, dict)]


def _source_matches(row, tables, identifier):
    source = row.get("source", {})
    return (isinstance(source, dict) and source.get("table") in tables and identifier
            and source.get("id") == identifier
            and row.get("record_id") == f"{source['table']}:{identifier}")


def _transfer_families(row):
    # Only observed risk facts qualify; an ordinary transfer with a known ID
    # does not provide another basis for confirming a suspected participant.
    families = set()
    if row.get("simo_flag") is True:
        families.add("simo")
    if row.get("customer_says_coached") is True:
        families.add("coaching")
    try:
        minutes, amount, loan = (float(row[field]) for field in
                                 ("minutes_after_disbursal", "amount", "loan_amount"))
        if (all(isfinite(value) for value in (minutes, amount, loan)) and loan > 0
                and 0 <= minutes <= 120 and amount >= 0.8 * loan
                and row.get("recipient_name_matches_applicant") is False
                and row.get("status") == "done"):
            families.add("cashout")
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return families


def independent_refs(refs, critical, *, case=None, app_id=None):
    """Conservative source check for one person's selected-version evidence.

    This checks for a separate observed basis, not guilt or source truth. A
    reviewer still evaluates the content. IDs alone, derived snapshots, normal
    transactions and evidence about another person cannot satisfy the guard.
    """
    if not case or not app_id:   # critical rỗng (cảnh báo chỉ từ tin báo) vẫn phải xét nguồn, không chặn cứng
        return []
    critical, selected = set(critical), set(refs)
    records = _review_records(case)
    transfers = [row for kind, row in records if kind == "transfer"
                 and _source_matches(row, {"transfers", "khach_transfers"}, row.get("transfer_id"))]
    accepted = set()
    relation_families = {"shared_device": "device", "shared_reference": "reference"}
    for kind, row in records:
        ref = row.get("record_id")
        if ref not in selected:
            continue
        if kind == "relation":
            family = relation_families.get(row.get("relation_type"))
            members = sorted(set(row.get("app_ids", [])))
            expected = "application_relation:" + str(row.get("relation_type")) + ":" + ":".join(members)
            if (family and family not in critical and app_id in members and len(members) == 2
                    and ref == expected and set(row.get("source_refs", [])) == {"apps:" + x for x in members}):
                accepted.add(ref)
        elif kind == "transfer" and row in transfers and row.get("app_id") == app_id:
            families = _transfer_families(row)
            if families and not families & critical and row.get("status") in {"done", "held"}:
                accepted.add(ref)
        elif kind == "report" and _source_matches(row, {"reports"}, row.get("report_id")):
            # Model classification or a bare numeric match is not verification.
            # Require the saved report's verified, bank/wallet-qualified match
            # to a source transfer belonging to the person under review.
            qualified = {node for node, basis in row.get("recipient_match_basis", {}).items()
                         if basis in {"bank_qualified_identifier", "wallet_identifier"}}
            if (row.get("verification_status") == "verified" and row.get("verdict") in {"scam", "suspicious"}
                    and not (row.get("reporter_is_victim") and app_id in row.get("reporter_app_ids", []))
                    and any(t.get("app_id") == app_id and t.get("recipient_node_id") in qualified for t in transfers)):
                accepted.add(ref)
    return [ref for ref in dict.fromkeys(refs) if ref in accepted]
