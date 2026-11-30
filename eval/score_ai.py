# path: eval/score_ai.py
# Chấm Thám tử AI theo cách nó thực sự kết luận: đánh giá CỤM (suspicious = đường dây nghi vấn) + vai trò từng hồ sơ.
import collections, json, sys
from pathlib import Path

rows = [json.loads(l) for l in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()]
gt = json.load(open("data/ground_truth.json", encoding="utf-8"))
fraud = {a for r in gt["fraud_rings"] for a in r["app_ids"]}
victims = {a for v in gt["victims"] for a in v["app_ids"]}


def line(flagged, vflag):
    hit = flagged & fraud
    return (f"kẻ gian {len(hit)}/{len(fraud)} · báo nhầm vô hại {len(flagged - fraud - victims)} · nạn nhân bị coi là gian "
            f"{len(flagged & victims)} · nạn nhân nhận ra {len(vflag & victims)}/{len(victims)} · kẻ gian bị coi là nạn nhân "
            f"{len(vflag & fraud)} · độ chính xác {len(hit) / max(len(flagged), 1):.0%}")


rule_flag = set().union(*[set(r["rule_members"]) for r in rows if r["rule_verdict"] == "fraud_ring"])
rule_vic = set().union(*[set(r["rule_victims"]) for r in rows])
ai_vic = {a for r in rows for a, role in (r.get("roles") or {}).items() if role == "possible_victim"} | set().union(*[set(r["victims"]) for r in rows])
ai_flag = {a for r in rows if r.get("cluster_level") == "suspicious" for a in r["app_ids"]} - ai_vic
ai_part = {a for r in rows for a, role in (r.get("roles") or {}).items() if role == "suspected_participant"}
print(f"{len(rows)} ca")
print("LUẬT                 :", line(rule_flag, rule_vic))
print("AI (cụm suspicious)  :", line(ai_flag, ai_vic))
print("AI (gán vai trò nghi):", line(ai_part, ai_vic))
print("trạng thái:", dict(collections.Counter(r["status"] for r in rows)), "· lý do:", dict(collections.Counter(r["reason"] for r in rows if r["status"] != "completed")))
print("mức cụm:", dict(collections.Counter(r.get("cluster_level") for r in rows)))
print("vai trò:", dict(collections.Counter(role for r in rows for role in (r.get("roles") or {}).values())))
print("TB bước/ca:", round(sum(r["steps"] for r in rows) / len(rows), 1), "· TB giây/ca:", round(sum(r["seconds"] for r in rows) / len(rows), 1))
by_ring = collections.defaultdict(lambda: [0, 0])
ring = {a: r["ring"] for r in gt["fraud_rings"] for a in r["app_ids"]}
for a in fraud:
    by_ring[ring[a]][1] += 1
    by_ring[ring[a]][0] += a in ai_flag
print("AI theo đường dây:", {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_ring.items())})
