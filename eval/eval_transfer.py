"""Compare rules, AI and their merge using transaction-time context, without scoring labels or current case/ring data."""
import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.backend import mock_ai
from app.backend.integration import BackendAI
from app.backend.store import Tools
from app.backend.evidence.credit import instant
from app.ai.service import AIService
from app.graph.normalize import account, name_match
from app.services.llm_factory import configured_tool_client
from eval.common import BudgetMeter, add_limits, latencies, preflight, resource_error

RANK = {"allow": 0, "warn": 1, "hold": 2}


def context_at(row, reports):
    cutoff = row["created_at"]
    elapsed = (instant(cutoff) - instant(row["disbursed_at"])).total_seconds() / 60
    if elapsed < 0:
        raise ValueError("A sampled transfer occurs before its loan disbursement")
    identity = account(row["to_type"], row["to_bank"], row["to_id"])
    exact = loose = 0
    for report in reports:
        if instant(report["reported_at"]) > instant(cutoff):
            continue
        analysis = json.loads(report["analysis"])
        if analysis.get("verdict") not in {"scam", "suspicious"}:
            continue
        canonical = analysis.get("canonical_indicators")
        if canonical is not None:
            exact += identity in canonical
        else:
            indicators = analysis.get("indicators", {})
            loose += row["to_id"] in indicators.get("accounts", []) + indicators.get("phones", [])
    return {
        "amount": int(row["amount"]), "loan_amount": int(row["loan_amount"]),
        "minutes_after_disbursal": elapsed,
        "to_name_matches_borrower": name_match(row["to_name"], row["borrower_name"]),
        "recipient_in_contacts": str(row["recipient_in_contacts"]).lower() == "true",
        "contact_saved_minutes_ago": int(row["contact_saved_minutes_ago"]) if row.get("contact_saved_minutes_ago") else None,
        "prior_transfers_to_recipient": int(row["prior_transfers_to_recipient"]),
        "simo_flag": str(row["simo_flag"]).lower() == "true",
        "to_wallet_age_days": row.get("to_wallet_age_days"), "note": row.get("note", ""),
        "times_reported": exact, "unscoped_report_count": loose,
        "ring_case": None, "balance": None,
    }


def select_transfers(store, truth, limit):
    fraud = {app for ring in truth["fraud_rings"] for app in ring["app_ids"]}
    victims = {app for group in truth["victims"] for app in group["app_ids"]}
    if fraud & victims:
        raise ValueError("Fraud/victim evaluation groups overlap")
    groups = {}
    for group, condition, values in (
        ("victim", "a.app_id=ANY(?)", sorted(victims)),
        ("fraud", "a.app_id=ANY(?)", sorted(fraud)),
        ("normal", "NOT a.app_id=ANY(?)", sorted(victims | fraud)),
    ):
        groups[group] = store.q(
            "SELECT t.*,a.app_id,a.amount AS loan_amount,a.disbursed_at,a.full_name AS borrower_name "
            "FROM transfers t JOIN apps a ON a.phone=t.from_wallet WHERE " + condition
            + " AND a.disbursed_at IS NOT NULL AND a.disbursed_at<>'' AND t.created_at>=a.disbursed_at "
              "ORDER BY t.created_at,t.transfer_id LIMIT ?", values, limit,
        )
    selected = []
    while len(selected) < limit and any(groups.values()):
        for group in ("victim", "fraud", "normal"):
            if groups[group] and len(selected) < limit:
                selected.append({"group": group, "source": groups[group].pop(0)})
    return selected


def summarize(rows):
    result = {}
    for group in ("victim", "fraud", "normal"):
        source = [row for row in rows if row["group"] == group]
        scored = [row for row in source if row.get("status") == "completed"]
        result[group] = {
            "attempted": len(source), "responses": len(scored),
            "resource_limited": sum(bool(row.get("resource_error")) for row in source),
            "model_errors": sum(row.get("status") == "failed" for row in source),
            "response_coverage": len(scored) / len(source) if source else None,
            **{mode: {"warned_or_held": sum(row[mode] != "allow" for row in scored),
                       "held": sum(row[mode] == "hold" for row in scored)} for mode in ("rules", "ai", "combined")},
        }
    return result


async def evaluate(args):
    store = Tools(args.database)
    try:
        truth = json.loads((args.data_dir / "ground_truth.json").read_text(encoding="utf-8"))
        selected = select_transfers(store, truth, args.limit)
        reports = store.q("SELECT reported_at,analysis FROM reports ORDER BY reported_at,report_id")
        for case in selected:
            case["context"] = context_at(case["source"], reports)
        meter = BudgetMeter(max_requests=args.max_requests, max_tokens=args.max_tokens)
        preflight(args, [row["source"]["transfer_id"] for row in selected], meter,
                  sampled_groups={group: sum(row["group"] == group for row in selected) for group in ("victim", "fraud", "normal")},
                  scope="Synthetic historical transactions; as-of reports and per-transfer SIMO/contact fields; no current ring/staff-status overlays")
        if not args.run:
            return {"selected": len(selected), "paid_requests": 0}
        client = configured_tool_client()
        client.ensure_ready()
        meter.attach(client)
        adapter = BackendAI(AIService(client), client, store)
        rows, gate = [], asyncio.Semaphore(args.concurrency)

        async def one(case):
            async with gate:
                if meter.stop_reason:
                    return
                source = case["source"]
                context = case["context"]
                baseline = mock_ai.check_transfer(context)["decision"]
                if context["unscoped_report_count"] and baseline == "allow":
                    baseline = "warn"
                row = {"case_id": source["transfer_id"], "app_id": source["app_id"], "group": case["group"],
                       "as_of": source["created_at"], "rules": baseline, "context": context}
                started = time.perf_counter()
                with meter.sample(row["case_id"]):
                    try:
                        actual = await adapter.check_transfer(context)
                        row.update(status="completed", ai=actual["decision"],
                                   combined=max((baseline, actual["decision"]), key=RANK.get), reasons=actual["reasons"])
                    except Exception as error:
                        row.update(status="failed", error=type(error).__name__, resource_error=resource_error(error=error))
                row["resource_error"] = row.get("resource_error") or meter.sample_resource_error(row["case_id"])
                if row["resource_error"]:
                    row["status"] = "resource_limited"
                row["seconds"] = round(time.perf_counter() - started, 3)
                rows.append(row)
                print(json.dumps({k: row.get(k) for k in ("case_id", "status", "resource_error", "seconds")}, ensure_ascii=False), flush=True)

        await asyncio.gather(*(one(case) for case in selected))
        result = {"model": client.model, "scope": "Same sampled source transactions for all three decision layers; synthetic labels remain outside model input",
                  "snapshot_limitations": ["No historical account-balance feed", "No historical investigated-ring or staff-verification overlays",
                                            "Stored report annotations are assumed available at reported_at; annotation availability/version history is not recorded"],
                  "cases": rows, "by_group": summarize(rows), "latency": latencies(rows), "budget": meter.summary()}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({k: result[k] for k in ("by_group", "latency", "budget")}, ensure_ascii=False), flush=True)
        return result
    finally:
        store.db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=Path("data/transfer-source-evaluation.json"))
    parser.add_argument("--database", default=os.environ.get("THIENLA_DB", "thienla.db"))
    add_limits(parser)
    return asyncio.run(evaluate(parser.parse_args(argv)))


if __name__ == "__main__":
    main()
