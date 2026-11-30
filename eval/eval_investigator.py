"""Evaluate stored alert snapshots without overwriting cases by default."""
import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.ai.service import AIService
from app.backend.agent_tools import BackendAgentTools
from app.backend.integration import BackendAI
from app.backend.store import Tools
from app.services.llm_factory import configured_tool_client
from eval.common import BudgetMeter, add_limits, append_jsonl, latencies, load_jsonl, preflight, resource_error, signature


POLICY_FILES = (
    "app/backend/investigation_prompt.md",
    "app/backend/integration/investigation.py",
    "app/agents/investigation/assessment_prompt.md",
    "app/agents/investigation/agent.py",
    "app/agents/investigation/coverage.py",
    "app/agents/investigation/workflow.py",
    "app/agents/investigation/schemas.py",
    "app/agents/investigation/context.py",
    "app/agents/investigation/assessments.py",
    "app/agents/investigation/prompt_resources.py",
    "app/agents/base.py",
    "app/backend/evidence/case_snapshot.py",
    "app/backend/evidence/validation.py",
    "app/backend/agent_tools.py",
    "app/services/deepseek_client.py",
    "app/services/json_payload.py",
    "app/utils/__init__.py",
    "app/utils/prompt.py",
)

POLICY_PROMPT_DIRS = (
    "app/agents/investigation/prompts",
    "app/backend/prompts",
    "app/backend/evidence/prompts",
    "app/backend/cases/prompts",
    "app/tools/prompts",
)


def investigation_policy(model, database, persist, *, source_root=ROOT):
    files = [source_root / name for name in POLICY_FILES]
    resources = {path for directory in POLICY_PROMPT_DIRS for path in (source_root / directory).rglob("*")
                 if path.is_file() and path.suffix.lower() in {".md", ".json"}}
    files.extend(sorted(resources, key=lambda path: path.relative_to(source_root).as_posix()))
    return signature(model, files=files,
                     extra={"database": str(database), "persist": persist})


def stable_recipient_token(value):
    return "recipient_" + signature("recipient-identity", extra=value)


def source_fingerprint(alert, baseline, snapshot, applications):
    # Ignore read time; preserve review timestamps and list order.
    snapshot = json.loads(json.dumps(snapshot))
    review = snapshot.get("data", {}).get("review_context")
    if isinstance(review, dict):
        review.pop("captured_at", None)
    body = baseline.get("body")
    body = json.loads(body) if isinstance(body, str) else body
    return signature("investigation-source", extra={
        "alert": alert,
        "baseline": {**baseline, "body": body},
        "snapshot": snapshot,
        # Tools.apps returns a set of scoped rows, without an ordering contract.
        "applications": sorted(applications, key=lambda row: row["app_id"]),
    })


def case_source(store, baseline):
    alert = store.alert(baseline["alert_id"])
    context = BackendAgentTools(store, alert)

    def token(value):
        # Hash-only aliases; actual investigations retain isolated recipient IDs.
        context.tokens[value] = stable_recipient_token(value)
        return context.tokens[value]

    context.token = token
    snapshot = context.call("read_case_snapshot", {"limit": 50})
    if not snapshot.get("ok"):
        return alert, None
    return alert, source_fingerprint(alert, baseline, snapshot, store.apps(context.ids))


def resume_matches(row, policy, source):
    return bool(row and source and row.get("evaluation_signature") == policy
                and row.get("source_signature") == source and not row.get("resource_error")
                and not resource_error(row.get("reason")))


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("output", type=Path)
    result.add_argument("--database", default=os.environ.get("THIENLA_DB", "thienla.db"))
    result.add_argument("--persist", action="store_true", help="Explicitly save completed cases to the source database")
    add_limits(result)
    return result


async def evaluate(args):
    store = Tools(args.database)
    try:
        source = store.q("SELECT alert_id,verdict,members,victims,body FROM cases ORDER BY alert_id")
        client = configured_tool_client()
        model = getattr(client, "model", None) or os.environ.get("LLM_MODEL_NAME") or "deepseek-flash"
        policy = investigation_policy(model, args.database, args.persist)
        prior, invalid = load_jsonl(args.output)
        previous = {row["alert_id"]: row for row in prior}
        selected, resumed = [], 0
        for baseline in source:
            alert, source_key = case_source(store, baseline)
            if resume_matches(previous.get(baseline["alert_id"]), policy, source_key):
                resumed += 1
                continue
            selected.append({**baseline, "_alert": alert, "_source_signature": source_key})
            if len(selected) >= args.limit:
                break
        meter = BudgetMeter(max_requests=args.max_requests, max_tokens=args.max_tokens)
        preflight(args, [r["alert_id"] for r in selected], meter, source_cases=len(source), resumed_cases=resumed,
                  invalid_resume_lines=invalid, persist_cases=args.persist, evaluation_signature=policy,
                  resume_note="Reuse requires matching policy and bounded source snapshot, cutoff, scoped applications and stored baseline. Reuse is disabled when the snapshot cannot be read.")
        if not args.run or not selected:
            return {"rows": [], "budget": meter.summary()}
        client.ensure_ready()
        meter.attach(client)
        adapter = BackendAI(AIService(client), client, store)
        adapter.guard = lambda: args.persist
        gate = asyncio.Semaphore(args.concurrency)
        rows = []

        async def one(baseline):
            async with gate:
                if meter.stop_reason:
                    return
                identifier = baseline["alert_id"]
                alert = baseline["_alert"]
                started, case, steps = time.perf_counter(), None, 0
                failure = None
                with meter.sample(identifier):
                    try:
                        async for event in adapter.investigate(alert):
                            if event["type"] == "step":
                                steps += 1
                            elif event["type"] == "case":
                                case = event["case"]
                    except Exception as error:
                        failure = resource_error(error=error)
                        case = {"status": "failed", "reason": type(error).__name__}
                case = case or {"status": "failed", "reason": "no_result"}
                failure = failure or meter.sample_resource_error(identifier) or resource_error(case.get("reason"))
                baseline_body = json.loads(baseline["body"])
                row = {
                    "alert_id": identifier, "app_ids": alert["app_ids"],
                    "source_case_count": len(source), "selected_case_count": len(selected),
                    "evaluation_signature": policy, "source_cutoff": alert["ts"],
                    "source_signature": baseline["_source_signature"],
                    "baseline_mode": baseline_body.get("mode", "unknown"),
                    "rule_verdict": baseline["verdict"], "rule_members": json.loads(baseline["members"]),
                    "rule_victims": json.loads(baseline["victims"]),
                    "verdict": case.get("verdict"), "status": "resource_limited" if failure else case.get("status"),
                    "resource_error": failure, "reason": case.get("reason"), "confidence": case.get("confidence"),
                    "members": case.get("members", []), "victims": case.get("victims", []),
                    "cluster_level": (case.get("cluster_assessment") or {}).get("level"),
                    "roles": {item["app_id"]: item["role"] for item in case.get("application_assessments") or []},
                    "assessment_coverage": case.get("assessment_coverage"),
                    "steps": steps, "seconds": round(time.perf_counter() - started, 3),
                    "usage": [r for r in meter.records if r["sample_id"] == identifier],
                }
                rows.append(row)
                append_jsonl(args.output, row)
                print(json.dumps({k: row[k] for k in ("alert_id", "status", "reason", "resource_error", "seconds")}, ensure_ascii=False), flush=True)

        await asyncio.gather(*(one(row) for row in selected))
        summary = {"cases_attempted": len(rows), "cases_completed": sum(row["status"] == "completed" for row in rows),
                   "resource_limited": sum(bool(row["resource_error"]) for row in rows), "latency": latencies(rows),
                   "budget": meter.summary(), "persist_cases": args.persist}
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return summary
    finally:
        store.db.close()


def main(argv=None):
    return asyncio.run(evaluate(parser().parse_args(argv)))


if __name__ == "__main__":
    main()
