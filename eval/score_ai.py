"""Score AI outcomes separately from unavailable API funds, quota or budgets."""
import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.common import latencies, load_jsonl, resource_error


def assessment_coverage_status(row):
    coverage = row.get("assessment_coverage")
    if not isinstance(coverage, dict):
        return "unknown"
    size, assessed = coverage.get("scope_size"), coverage.get("assessed")
    if type(size) is not int or type(assessed) is not int or size <= 0:
        return "unknown"
    if (assessed != size or size != len(set(row.get("app_ids", [])))
            or coverage.get("unassessed_app_ids") or coverage.get("scope_truncated")):
        return "partial"
    if "unassessed_app_ids" not in coverage or "scope_truncated" not in coverage:
        return "unknown"
    return "full"


def score(rows, truth):
    rows = list({row["alert_id"]: row for row in rows}.values())
    limited = [row for row in rows if row.get("resource_error") or resource_error(row.get("reason"))]
    eligible = [row for row in rows if row not in limited]
    terminal_completed = [row for row in eligible if row.get("status") == "completed"]
    completed = [row for row in terminal_completed if assessment_coverage_status(row) == "full"]
    partial = [row for row in terminal_completed if assessment_coverage_status(row) == "partial"]
    coverage_unknown = [row for row in terminal_completed if assessment_coverage_status(row) == "unknown"]
    planned = max((row.get("selected_case_count", len(rows)) for row in rows), default=0)
    scope = {app for row in eligible for app in row.get("app_ids", [])}
    fraud_applications = {app for ring in truth["fraud_rings"] for app in ring["app_ids"]} & scope
    takeover_owners = {app for ring in truth["fraud_rings"]
                       if ring.get("type") == "account_takeover_ekyc_bypass" for app in ring["app_ids"]}
    victims = ({app for group in truth["victims"] for app in group["app_ids"]} | takeover_owners) & scope
    participants_expected = fraud_applications - victims

    def quality(flagged, recognized, population=scope, *, application_level=False):
        positives = fraud_applications if application_level else participants_expected
        known_fraud, known_victims = positives & population, victims & population
        hits = flagged & known_fraud
        return {"fraud_found": len(hits), "fraud_in_scope": len(known_fraud),
                "benign_flagged": len(flagged - known_fraud - known_victims), "victims_as_offenders": len(flagged & known_victims),
                "victims_recognized": len(recognized & known_victims), "victims_in_scope": len(known_victims),
                "fraud_as_victims": len(recognized & participants_expected & population),
                "precision": len(hits) / len(flagged) if flagged else None}

    def application_quality(flagged, population=scope):
        known_fraud = fraud_applications & population
        hits = flagged & known_fraud
        return {"fraudulent_applications_found": len(hits), "fraudulent_applications_in_scope": len(known_fraud),
                "nonfraudulent_applications_flagged": len(flagged - known_fraud),
                "precision": len(hits) / len(flagged) if flagged else None}

    ai_victims = {app for row in terminal_completed for app, role in (row.get("roles") or {}).items() if role == "possible_victim"}
    ai_victims |= {app for row in terminal_completed for app in row.get("victims", [])}
    suspicious_scope = {app for row in terminal_completed if row.get("cluster_level") == "suspicious" for app in row["app_ids"]}
    cluster_flags = suspicious_scope - ai_victims
    participants = {app for row in terminal_completed for app, role in (row.get("roles") or {}).items() if role == "suspected_participant"}
    participants |= {app for row in terminal_completed for app in row.get("members", [])}
    baseline = [row for row in eligible if row.get("baseline_mode") in {"mock", "rules"}]
    baseline_scope = {app for row in baseline for app in row.get("app_ids", [])}
    rule_flags = {app for row in baseline if row.get("rule_verdict") == "fraud_ring" for app in row.get("rule_members", [])}
    rule_victims = {app for row in baseline for app in row.get("rule_victims", [])}
    return {
        "attempted_alerts": len(rows), "resource_limited_alerts": len(limited),
        "quality_evaluable_alerts": len(eligible), "completed_alerts": len(completed),
        "completion_rate": len(completed) / len(eligible) if eligible else None,
        "terminal_completed_alerts": len(terminal_completed),
        "partial_assessment_alerts": len(partial), "coverage_unknown_alerts": len(coverage_unknown),
        "completion_definition": "Completed means every scoped application was assessed with explicit, untruncated coverage; historical rows without coverage are not counted as full completion.",
        "role_quality_definition": "Roles include all accepted terminal results, including partial results; unassessed scope remains in the recall denominator. Account-takeover wallet owners and explicitly labelled victims are victim-role positives, excluded from suspected-participant positives. Cluster suspicion is triage, not an individual offender finding.",
        "application_quality_definition": "Fraudulent-application detection includes account-takeover loans even when their wallet owners are correctly identified as possible victims. A suspicious cluster flags its scoped applications for review, without establishing their owners' roles. ai_cluster_suspicion retains the historical exclusion of AI-recognized victims; use ai_fraudulent_applications for application detection.",
        "planned_alerts": planned, "unattempted_alerts": max(0, planned - len(rows)),
        "quality_run_complete": not limited and bool(rows) and len(rows) == planned,
        "scope": "Selected, non-resource-limited alert snapshots; synthetic labels are not production accuracy.",
        "ai_cluster_suspicion": quality(cluster_flags, ai_victims, application_level=True),
        "ai_fraudulent_applications": application_quality(suspicious_scope),
        "ai_individual_roles": quality(participants, ai_victims),
        "stored_rule_baseline": quality(rule_flags, rule_victims, baseline_scope) if baseline else None,
        "stored_rule_application_baseline": application_quality(rule_flags, baseline_scope) if baseline else None,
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
