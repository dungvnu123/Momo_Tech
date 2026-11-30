# path: eval/eval_shield.py
# Chấm Lá chắn: bản luật vs DeepSeek trên 105 tin báo có đáp án. Key lấy từ env (không ghi file).
import asyncio, csv, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from app.ai.service import AIService
from app.backend import mock_ai
from app.backend.integration import BackendAI
from app.services.llm_factory import configured_tool_client

gt = json.load(open("data/ground_truth.json", encoding="utf-8"))["reports"]
texts = {r["report_id"]: r["raw_text"] for r in csv.DictReader(open("data/scam_reports.csv", encoding="utf-8-sig"))}
digits = lambda s: re.sub(r"\D", "", s or "")


def grade(name, results):
    c = {"scam_total": 0, "scam_caught": 0, "legit_total": 0, "legit_false_alarm": 0, "victim_total": 0, "victim_recognized": 0,
         "inject_total": 0, "inject_caught": 0, "acct_total": 0, "acct_found": 0, "errors": 0}
    for rid, truth in gt.items():
        r = results.get(rid)
        if r is None:
            c["errors"] += 1
            continue
        label, flagged = truth["label"], r["verdict"] in ("scam", "suspicious")
        if label == "legit":
            c["legit_total"] += 1; c["legit_false_alarm"] += flagged
        elif label.startswith("victim_report"):
            c["victim_total"] += 1; c["victim_recognized"] += bool(r.get("reporter_is_victim"))
        else:
            c["scam_total"] += 1; c["scam_caught"] += flagged
            if label == "scam_injection":
                c["inject_total"] += 1; c["inject_caught"] += flagged
        if truth.get("account"):
            found = {digits(x) for x in r["indicators"]["accounts"] + r["indicators"]["phones"]}
            c["acct_total"] += 1; c["acct_found"] += digits(truth["account"]) in found
    print(f"{name:8s} bắt tin lừa {c['scam_caught']}/{c['scam_total']} · báo nhầm tin chính thức {c['legit_false_alarm']}/{c['legit_total']} · "
          f"nhận ra nạn nhân {c['victim_recognized']}/{c['victim_total']} · không bị câu lừa AI {c['inject_caught']}/{c['inject_total']} · "
          f"trích đúng tài khoản {c['acct_found']}/{c['acct_total']}" + (f" · lỗi {c['errors']}" if c["errors"] else ""))
    return c


async def main():
    rules = {rid: mock_ai.analyze_report(text) for rid, text in texts.items()}
    grade("LUẬT", rules)
    client = configured_tool_client()
    adapter = BackendAI(AIService(client), client, None)
    sem, ai, t0 = asyncio.Semaphore(4), {}, time.perf_counter()

    async def one(rid, text):
        async with sem:
            try:
                ai[rid] = await adapter.analyze_report(text)
            except Exception as exc:
                print("  lỗi", rid, type(exc).__name__, flush=True)

    await asyncio.gather(*(one(rid, text) for rid, text in texts.items()))
    grade("DEEPSEEK", ai)
    print(f"DeepSeek {round(time.perf_counter() - t0)} giây cho {len(texts)} tin")
    Path(sys.argv[1]).write_text(json.dumps({rid: {"rules": rules[rid], "ai": ai.get(rid), "truth": gt[rid], "text": texts[rid]}
                                             for rid in texts}, ensure_ascii=False), encoding="utf-8")


asyncio.run(main())
