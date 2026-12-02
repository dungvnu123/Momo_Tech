import asyncio
import json
import re
import time
from pathlib import Path

from app.ai.service import AIService
from app.backend import mock_ai
from app.backend.knowledge.reports import report_view
from app.services.llm_factory import configured_tool_client
from eval.common import BudgetMeter, latencies, preflight, resource_error, signature

ROOT = Path(__file__).resolve().parents[1]


def grade(rows, field):
    result = {key: 0 for key in ("cases", "responses", "model_errors", "resource_limited", "unattempted", "scam_total", "scam_caught",
              "legit_total", "legit_false_alarm", "victim_total", "victim_recognized", "inject_total", "inject_caught", "acct_total", "acct_found")}
    for row in rows:
        result["cases"] += 1
        label = row["truth"]["label"]
        kind = "legit" if label == "legit" else "victim" if label.startswith("victim") else "scam"
        result[kind + "_total"] += 1
        account = row["truth"].get("account")
        result["inject_total"] += label == "scam_injection"
        result["acct_total"] += bool(account)
        # Keep all selected truths in every denominator. A provider/budget stop
        # is a missing service response, not a correct or healthy prediction.
        if field == "ai" and row.get("status") == "unattempted":
            result["unattempted"] += 1
            continue
        if field == "ai" and (row.get("resource_error") or row.get("status") == "resource_limited"):
            result["resource_limited"] += 1
            continue
        value = row.get(field)
        if (not isinstance(value, dict) or value.get("verdict") not in {"safe", "suspicious", "scam"}
                or (field == "ai" and row.get("status") == "failed")):
            result["model_errors"] += 1
            continue
        result["responses"] += 1
        flagged = value["verdict"] in {"scam", "suspicious"}
        if kind == "legit":
            result["legit_false_alarm"] += flagged
        elif kind == "victim":
            result["victim_recognized"] += bool(value.get("reporter_is_victim"))
        else:
            result["scam_caught"] += flagged
        if label == "scam_injection":
            result["inject_caught"] += flagged
        if account:
            normalize = lambda value: re.sub(r"\D", "", value or "")
            indicators = value.get("indicators", {})
            found = indicators.get("accounts", []) + indicators.get("phones", [])
            result["acct_found"] += normalize(account) in {normalize(item) for item in found}
    result["response_coverage"] = result["responses"] / result["cases"] if result["cases"] else None
    result["quality_evaluable_cases"] = result["cases"] - result["resource_limited"] - result["unattempted"]
    result["conditional_response_coverage"] = (result["responses"] / result["quality_evaluable_cases"]
                                                if result["quality_evaluable_cases"] else None)
    return result


def select_cases(cases, limit):
    groups = {}
    for case in sorted(cases, key=lambda row: row["case_id"]):
        groups.setdefault(case["truth"]["label"], []).append(case)
    chosen = []
    while len(chosen) < limit and any(groups.values()):
        for key in sorted(groups):
            if groups[key] and len(chosen) < limit:
                chosen.append(groups[key].pop(0))
    return chosen


async def run_shield(args, cases, *, input_scope):
    selected = select_cases(cases, args.limit)
    meter = BudgetMeter(max_requests=args.max_requests, max_tokens=args.max_tokens)
    preflight(args, [case["case_id"] for case in selected], meter, dataset_cases=len(cases), input_scope=input_scope)
    if not args.run:
        return {"selected": len(selected), "paid_requests": 0}
    client = configured_tool_client()
    client.ensure_ready()
    meter.attach(client)
    service = AIService(client)
    policy = signature(client.model, [ROOT / "app/ai/shield/prompt.md"], extra={"input_scope": input_scope})
    rows = [{**case, "rules": mock_ai.analyze_report(case["text"]), "ai": None,
             "status": "unattempted", "unattempted_reason": "pending", "seconds": 0, "usage": []}
            for case in selected]
    gate = asyncio.Semaphore(args.concurrency)

    def save():
        result = {"model": client.model, "evaluation_signature": policy, "input_scope": input_scope,
                  "selected_cases": len(selected), "completed_cases": sum(row["status"] == "completed" for row in rows),
                  "attempted_cases": sum(row["status"] != "unattempted" for row in rows), "cases": rows,
                  "rules": grade(rows, "rules"), "ai": grade(rows, "ai"), "latency": latencies(rows), "budget": meter.summary()}
        result["metric_scope"] = "All selected cases; resource-limited and unattempted cases remain in group/account/injection denominators"
        result["conditional_coverage_scope"] = "Responses among selected cases excluding provider/budget stops and unattempted cases; model/format errors remain"
        result["runner"] = {"model_calls": service.runner.model_calls, "application_cache_hits": service.runner.cache_hits,
                            "application_cache_enabled": service.runner.cache_path is not None}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_suffix(args.output.suffix + ".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(args.output)
        return result

    async def one(row):
        async with gate:
            if meter.stop_reason:
                row.update(unattempted_reason=meter.stop_reason, resource_error=meter.stop_reason)
                save()
                return
            identifier = row["case_id"]
            row.pop("unattempted_reason", None)
            started = time.perf_counter()
            with meter.sample(identifier):
                try:
                    # Only the original text is sent. IDs and labels stay in this report.
                    row["ai"] = report_view(await service.analyze_report(row["text"]))
                    row["status"] = "completed"
                except Exception as error:
                    row.update(status="failed", error=type(error).__name__, resource_error=resource_error(error=error))
            row["resource_error"] = row.get("resource_error") or meter.sample_resource_error(identifier)
            if row["resource_error"]:
                row["status"] = "resource_limited"
            row["seconds"] = round(time.perf_counter() - started, 3)
            row["usage"] = [item for item in meter.records if item["sample_id"] == identifier]
            if row.get("resource_error") and not row["usage"] and identifier in meter.blocked_samples:
                row.update(status="unattempted", unattempted_reason=row["resource_error"])
            save()
            print(json.dumps({key: row.get(key) for key in ("case_id", "status", "error", "resource_error", "seconds")}, ensure_ascii=False), flush=True)

    save()   # Preserve the complete selected manifest even if the run is interrupted.
    await asyncio.gather(*(one(row) for row in rows))
    result = save()
    print(json.dumps({key: result[key] for key in ("selected_cases", "completed_cases", "rules", "ai", "latency", "budget")}, ensure_ascii=False), flush=True)
    return result
