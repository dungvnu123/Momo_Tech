# path: app/ai/evaluation/robustness_eval.py
"""Đo "Kiểm tra giả thuyết" trên dữ liệu mô phỏng: cụm nào mong manh, bỏ thử IP thì sao — đối chiếu đáp án.

Chạy (DB đã build): uv run python -X utf8 -m app.ai.evaluation.robustness_eval [data/ground_truth.json]
Đáp án chỉ dùng để CHẤM, không đi vào luật.
"""
import json
import sys
from collections import Counter
from pathlib import Path

from app.backend.evidence import robustness
from app.backend.store import Tools


def truth_labels(truth):
    """app_id → 'gian lận' | 'nạn nhân' | 'vô hại'. Đường dây chiếm ví (F) là nạn nhân, đúng như cách chấm ở evaluation/triage."""
    label = {}
    for ring in truth["fraud_rings"]:
        for x in ring["app_ids"]:
            label[x] = "nạn nhân" if ring["type"] == "account_takeover_ekyc_bypass" else "gian lận"
    for v in truth["victims"]:
        for x in v["app_ids"]:
            label.setdefault(x, "nạn nhân")
    return label


def cluster_truth(app_ids, label):
    kinds = {label.get(x, "vô hại") for x in app_ids}
    return "gian lận" if "gian lận" in kinds else "nạn nhân" if "nạn nhân" in kinds else "vô hại"


def evaluate(tools, truth):
    label = truth_labels(truth)
    rows = tools.q("SELECT DISTINCT ON (cid) cid, signals, n_reports, app_ids FROM alerts "
                   "WHERE kind='cluster' ORDER BY cid, ts DESC")
    table, ip = Counter(), []
    for r in rows:
        signals, ids, n = json.loads(r["signals"]), json.loads(r["app_ids"]), r["n_reports"] or 0
        kind = cluster_truth(ids, label)
        table[(kind, robustness.robustness(signals, n)["label"])] += 1
        if "ip" in robustness.present_families(signals):
            after = robustness.drop_signals(signals, n, "ip")["after"]["decision"]
            ip.append({"cid": r["cid"], "truth": kind, "after": after})
    return {"clusters": len(rows), "table": table, "drop_ip": ip}


def main(path="data/ground_truth.json"):
    truth = json.loads(Path(path).read_text(encoding="utf-8"))
    tools = Tools()
    result = evaluate(tools, truth)
    print(f"{result['clusters']} cụm (cảnh báo mới nhất mỗi cụm)")
    print(f"{'Cụm thật sự là':<12} {'Số cụm':>7} {'Mong manh':>10}")
    for kind in ("vô hại", "nạn nhân", "gian lận"):
        total = result["table"][(kind, "solid")] + result["table"][(kind, "fragile")]
        print(f"{kind:<12} {total:>7} {result['table'][(kind, 'fragile')]:>10}")
    lost = [x for x in result["drop_ip"] if x["after"] != "investigate"]
    print(f"Bỏ thử IP: {len(result['drop_ip'])} cụm có IP → {len(lost)} hết căn cứ: "
          + ", ".join(f"{x['cid']} ({x['truth']})" for x in lost))
    kept = [x for x in result["drop_ip"] if x["after"] == "investigate"]
    print("Vẫn đủ căn cứ: " + (", ".join(f"{x['cid']} ({x['truth']})" for x in kept) or "—"))


if __name__ == "__main__":
    main(*sys.argv[1:])
