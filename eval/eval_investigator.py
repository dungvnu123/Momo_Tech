# path: eval/eval_investigator.py
# Chạy Thám tử (song song 4 ca) trên đúng các ca bản luật đã điều tra, so với đáp án mô phỏng. Key lấy từ biến môi trường (không ghi file).
import asyncio, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from app.ai.service import AIService
from app.backend.integration import BackendAI
from app.backend.store import Tools
from app.services.llm_factory import configured_tool_client

OUT = Path(sys.argv[1])
gt = json.load(open("data/ground_truth.json", encoding="utf-8"))
fraud = {a: r["ring"] for r in gt["fraud_rings"] for a in r["app_ids"]}
victims = {a for v in gt["victims"] for a in v["app_ids"]}


async def main():
    store = Tools("thienla.db")
    client = configured_tool_client()
    client.ensure_ready()
    adapter = BackendAI(AIService(client), client, store)
    rule = {r["alert_id"]: r for r in store.q("SELECT alert_id, verdict, members, victims FROM cases ORDER BY alert_id")}
    done = {json.loads(l)["alert_id"] for l in OUT.read_text(encoding="utf-8").splitlines()} if OUT.exists() else set()
    gate = asyncio.Semaphore(4)

    async def one(i, aid, r):
      async with gate:
          alert = store.alert(aid)
          t0, case, steps = time.perf_counter(), None, 0
          try:
              async for ev in adapter.investigate(alert):
                  if ev["type"] == "step":
                      steps += 1
                  elif ev["type"] == "case":
                      case = ev["case"]
          except Exception as exc:
              case = {"status": "failed", "reason": type(exc).__name__}
          row = {"alert_id": aid, "app_ids": alert["app_ids"], "rule_verdict": r["verdict"], "rule_members": json.loads(r["members"]),
                 "rule_victims": json.loads(r["victims"]), "verdict": (case or {}).get("verdict"), "status": (case or {}).get("status"),
                 "reason": (case or {}).get("reason"), "confidence": (case or {}).get("confidence"),
                 "members": (case or {}).get("members", []), "victims": (case or {}).get("victims", []),
                 "cluster_level": ((case or {}).get("cluster_assessment") or {}).get("level"),
                 "roles": {x["app_id"]: x["role"] for x in (case or {}).get("application_assessments") or []},
                 "steps": steps, "seconds": round(time.perf_counter() - t0, 1)}
          with OUT.open("a", encoding="utf-8") as f:
              f.write(json.dumps(row, ensure_ascii=False) + "\n")
          print(f"[{i}/{len(rule)}] {aid} luật={r['verdict']} ai={row['verdict']} ({row['status']}) {row['steps']} bước {row['seconds']}s", flush=True)


    await asyncio.gather(*(one(i, aid, r) for i, (aid, r) in enumerate(rule.items(), 1) if aid not in done))


asyncio.run(main())
