# path: app/backend/evidence/links.py
"""Liên kết giữa các hồ sơ của một cảnh báo — dùng chung cho đồ thị chi tiết và kiểm tra giả thuyết."""


def alert_links(tools, a):
    """Trả (rows, keys, reported, flows): keys = {(loại, giá trị): {app_id}}, reported = {report_id: {node đích}}."""
    from app.backend.agent_tools import BackendAgentTools   # import muộn: tránh vòng import
    from app.backend.evidence.transactions import money_flow
    rows = tools.apps(a["app_ids"])
    keys = {}
    for r in rows:
        ks = [("dev", r["device_id"]), ("ref", r["ref1_phone"]), ("ref", r["ref2_phone"])]
        if r["ip_type"] in ("vpn", "datacenter"):
            ks.append(("ip", r["ip"].rsplit(".", 1)[0] + ".0/24"))
        elif r["ip_type"] == "residential" and a["signals"].get("home_ip_burst"):   # cùng nguồn với engine._home_ip_burst
            ks.append(("ip", r["ip"]))
        if int(r["sim_age_days"]) < 30:
            ks.append(("sim", r["phone"][:8] + "xx"))
        for k in ks:
            keys.setdefault(k, set()).add(r["app_id"])
    snapshot = BackendAgentTools(tools, a)
    reports = snapshot.reports()
    flows = money_flow(snapshot, a["app_ids"], reports, limit=10**6)
    for to_id, senders in flows["shared_recipients"].items():
        keys[("rcv", to_id)] = set(senders)
    # Tin báo → tài khoản nhận → hồ sơ: tài khoản bị tố thì hiện, dù chỉ 1 hồ sơ chuyển vào
    reported = {}
    for t in flows["transfers"]:
        for rid in t["report_ids"]:
            keys.setdefault(("rcv", t["recipient_node_id"]), set()).add(t["app_id"])
            reported.setdefault(rid, set()).add(f"rcv:{t['recipient_node_id']}")
    for r in reports:   # người báo là nạn nhân và có hồ sơ trong cụm → nối thẳng tới hồ sơ đó
        if r["reporter_is_victim"]:
            reported.setdefault(r["report_id"], set()).update(set(r["reporter_app_ids"]) & set(a["app_ids"]))
    return rows, keys, reported, flows
