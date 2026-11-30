"""Score AI outcomes separately from unavailable API funds, quota or budgets."""
import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.common import latencies, load_jsonl, resource_error


def score(rows, truth):
    rows = list({row["alert_id"]: row for row in rows}.values())
    limited = [row for row in rows if row.get("resource_error") or resource_error(row.get("reason"))]
    eligible = [row for row in rows if row not in limited]
    completed = [row for row in eligible if row.get("status") == "completed"]
    planned = max((row.get("selected_case_count", len(rows)) for row in rows), default=0)
    scope = {app for row in eligible for app in row.get("app_ids", [])}
    fraud = {app for ring in truth["fraud_rings"] for app in ring["app_ids"]} & scope
    victims = {app for group in truth["victims"] for app in group["app_ids"]} & scope

    def quality(flagged, recognized, population=scope):
        known_fraud, known_victims = fraud & population, victims & population
        hits = flagged & known_fraud
        return {"fraud_found": len(hits), "fraud_in_scope": len(known_fraud),
                "benign_flagged": len(flagged - known_fraud - known_victims), "victims_as_offenders": len(flagged & known_victims),
                "victims_recognized": len(recognized & known_victims), "victims_in_scope": len(known_victims),
                "fraud_as_victims": len(recognized & known_fraud),
                "precision": len(hits) / len(flagged) if flagged else None}

    ai_victims = {app for row in completed for app, role in (row.get("roles") or {}).items() if role == "possible_victim"}
    ai_victims |= {app for row in completed for app in row.get("victims", [])}
    cluster_flags = {app for row in completed if row.get("cluster_level") == "suspicious" for app in row["app_ids"]} - ai_victims
    participants = {app for row in completed for app, role in (row.get("roles") or {}).items() if role == "suspected_participant"}
    baseline = [row for row in eligible if row.get("baseline_mode") in {"mock", "rules"}]
    baseline_scope = {app for row in baseline for app in row.get("app_ids", [])}
    rule_flags = {app for row in baseline if row.get("rule_verdict") == "fraud_ring" for app in row.get("rule_members", [])}
    rule_victims = {app for row in baseline for app in row.get("rule_victims", [])}
    return {
        "attempted_alerts": len(rows), "resource_limited_alerts": len(limited),
        "quality_evaluable_alerts": len(eligible), "completed_alerts": len(completed),
        "completion_rate": len(completed) / len(eligible) if eligible else None,
        "planned_alerts": planned, "unattempted_alerts": max(0, planned - len(rows)),
        "quality_run_complete": not limited and bool(rows) and len(rows) == planned,
        "scope": "Selected, non-resource-limited alert snapshots; synthetic labels are not production accuracy.",
        "ai_cluster_suspicion": quality(cluster_flags, ai_victims),
        "ai_individual_roles": quality(participants, ai_victims),
        "stored_rule_baseline": quality(rule_flags, rule_victims, baseline_scope) if baseline else None,
        "rule_baseline_alerts": len(baseline),
        "non_rule_baselines_excluded": len(eligible) - len(baseline),
        "statuses": dict(collections.Counter(row.get("status") for row in rows)),
        "resource_errors": dict(collections.Counter(row.get("resource_error") or resource_error(row.get("reason")) for row in limited)),
        "model_failure_reasons": dict(collections.Counter(row.get("reason") for row in eligible if row.get("status") != "completed")),
        "latency": latencies(rows),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--ground-truth", type=Path, default=Path("data/ground_truth.json"))
    args = parser.parse_args(argv)
    rows, invalid = load_jsonl(args.input)
    result = score(rows, json.loads(args.ground_truth.read_text(encoding="utf-8")))
    result["invalid_log_lines"] = invalid
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


if __name__ == "__main__":
    main()
