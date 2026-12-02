"""Report a labelled Shield run without hiding missing cases or provider failures.

This module reads files only. It never imports the model client, accesses a
database, or estimates a price from an unverified model name.
"""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re


TOKEN_KEYS = ("input_tokens", "cache_hit_tokens", "cache_miss_tokens", "output_tokens", "total_tokens")
RESOURCE_FAILURES = {"authentication", "authorization", "insufficient_balance", "rate_limit", "evaluation_budget"}


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _fraction(count, denominator):
    return {"count": count, "denominator": denominator, "rate": count / denominator if denominator else None}


def _truth(record):
    truth = record.get("truth") if isinstance(record.get("truth"), dict) else record
    return {"label": truth.get("label"), "account": truth.get("account")}


def _group(label):
    if not isinstance(label, str):
        return "unknown"
    if label == "legit":
        return "legit"
    if isinstance(label, str) and label.startswith("victim"):
        return "victim"
    return "scam" if label in {"scam", "scam_injection"} else "unknown"


def _normalize(value):
    return re.sub(r"\D", "", value) if isinstance(value, str) else ""


def _response(value):
    """Validate every field used by these metrics; do not coerce truthy strings."""
    if not isinstance(value, dict):
        return None, "missing_response" if value is None else "response_not_object"
    if not isinstance(value.get("verdict"), str) or value["verdict"] not in {"scam", "suspicious", "safe"}:
        return None, "invalid_verdict"
    if not isinstance(value.get("reporter_is_victim"), bool):
        return None, "invalid_victim_flag"
    indicators = value.get("indicators")
    if not isinstance(indicators, dict):
        return None, "invalid_indicators"
    for kind in ("accounts", "phones"):
        entries = indicators.get(kind)
        if not isinstance(entries, list) or any(not isinstance(entry, str) for entry in entries):
            return None, "invalid_" + kind
    return value, None


def _selection(payload, manifest, rows):
    warnings, expected = [], {}
    if manifest is not None:
        if isinstance(manifest, list):
            records = manifest
        elif isinstance(manifest, dict):
            records = manifest.get("cases", manifest.get("selected_case_ids", manifest.get("case_ids")))
        else:
            records = None
        if not isinstance(records, list):
            raise ValueError("Manifest must contain a case array or selected case IDs")
        source = "frozen_manifest"
    else:
        records = payload.get("selected_case_ids", payload.get("case_ids"))
        source = "evaluation_selected_ids"
        if records is None:
            records = list(dict.fromkeys(row.get("case_id") for row in rows if isinstance(row, dict) and row.get("case_id")))
            source = "recorded_ids_only"
            warnings.append("No manifest or selected IDs: unrecorded case identities and labels cannot be reconstructed.")
        if not isinstance(records, list):
            raise ValueError("Selected case IDs must be an array")
    identifiers = []
    for record in records:
        identifier = record if isinstance(record, str) else record.get("case_id") if isinstance(record, dict) else None
        if not isinstance(identifier, str) or not identifier:
            raise ValueError("Selected cases require nonempty string IDs")
        if identifier in identifiers:
            raise ValueError("Duplicate selected case ID: " + identifier)
        identifiers.append(identifier)
        if isinstance(record, dict):
            expected[identifier] = record
    requested = payload.get("selected_cases")
    unknown = 0
    if manifest is None and source == "recorded_ids_only" and _count(requested):
        unknown = max(0, requested - len(identifiers))
    if _count(requested) and requested != len(identifiers) + unknown:
        warnings.append("Evaluator selected_cases differs from the explicit selection; explicit IDs are authoritative.")
    return identifiers, expected, unknown, source, warnings


def _execution_failure(row):
    resource = row.get("resource_error")
    if isinstance(resource, str) and resource in RESOURCE_FAILURES:
        return "resource", resource
    if resource:
        return "provider" if resource == "provider_unavailable" else "resource", str(resource)
    error = row.get("error") or row.get("reason")
    if row.get("status") == "resource_limited":
        return "resource", str(error or "unspecified_resource_failure")
    if row.get("status") == "failed":
        return "processing", str(error or "unspecified_processing_failure")
    return None, None


def _latency(values):
    values = sorted(value for value in values if _number(value))

    def percentile(fraction):
        if not values:
            return None
        position = (len(values) - 1) * fraction
        lower, upper = math.floor(position), math.ceil(position)
        return round(values[lower] + (values[upper] - values[lower]) * (position - lower), 3)

    return {"samples": len(values), "p50_seconds": percentile(.5), "p95_seconds": percentile(.95),
            "min_seconds": min(values) if values else None, "max_seconds": max(values) if values else None}


def _usage(payload, rows):
    records = [item for row in rows if isinstance(row, dict) and isinstance(row.get("usage"), list)
               for item in row["usage"] if isinstance(item, dict)]
    budget = payload.get("budget") if isinstance(payload.get("budget"), dict) else {}
    source = "per_attempt_records"
    if records:
        totals = {key: sum(item[key] for item in records if _count(item.get(key)))
                  if any(_count(item.get(key)) for item in records) else None for key in TOKEN_KEYS}
    else:
        observed = budget.get("usage") if isinstance(budget.get("usage"), dict) else {}
        # The evaluator writes zero sums even when no attempt supplied usage.
        known = any(_count(observed.get(key)) and observed[key] > 0 for key in TOKEN_KEYS)
        totals = {key: observed.get(key) if known and _count(observed.get(key)) else None for key in TOKEN_KEYS}
        source = "evaluator_budget_totals" if known else "unavailable"
    missing = budget.get("attempts_without_usage")
    if not _count(missing):
        missing = sum(not _count(item.get("total_tokens")) for item in records) if records else None
    attempts = budget.get("http_attempts")
    return {"source": source, "observed_record_count": len(records), "tokens": totals,
            "http_attempts": attempts if _count(attempts) else None, "attempts_without_usage": missing,
            "budget_stop_reason": budget.get("stop_reason"),
            "cost": {"status": "unknown", "amount": None, "currency": None,
                     "reason": "No verified price configuration was supplied; tokens are not a currency amount."}}


def _system_summary(cases, system):
    rows = [case[system] for case in cases]
    groups = {}
    for group in ("scam", "legit", "victim", "unknown"):
        selected = [case for case in cases if case["group"] == group]
        valid = [case for case in selected if case[system]["valid_response"]]
        correct = sum(case[system]["primary_success"] is True for case in selected)
        item = {"selected": len(selected), "valid_responses": len(valid), "unavailable": len(selected) - len(valid),
                "label_evaluable": group != "unknown",
                "success_all_selected": _fraction(correct, len(selected) if group != "unknown" else 0),
                "success_among_valid": _fraction(correct, len(valid) if group != "unknown" else 0)}
        if group == "legit":
            false = sum(case[system].get("flagged") is True for case in valid)
            item["false_alerts_among_valid"] = _fraction(false, len(valid))
        groups[group] = item
    expected = [case for case in cases if case["expected_account_normalized"]]
    valid = [case for case in expected if case[system]["valid_response"]]
    found = sum(case[system]["account_found"] is True for case in expected)
    no_target = [case for case in cases if case["expected_account"] is None]
    valid_no_target = [case for case in no_target if case[system]["valid_response"]]
    candidates = [case for case in valid_no_target if case[system]["unexpected_indicator_candidates"]]
    return {"valid_responses": sum(row["valid_response"] for row in rows), "groups": groups,
            "target_account_extraction": {"expected_cases": len(expected), "valid_responses": len(valid),
                "found_all_selected": _fraction(found, len(expected)), "found_among_valid": _fraction(found, len(valid)),
                "definition": "Expected account digits found in accounts or phones; this is not extraction precision."},
            "unexpected_indicator_candidates": {"selected_without_gold_target": len(no_target),
                "valid_without_gold_target": len(valid_no_target),
                "cases_with_candidates_among_valid": _fraction(len(candidates), len(valid_no_target)),
                "candidate_identifier_count": sum(len(case[system]["unexpected_indicator_candidates"]) for case in candidates),
                "by_group": dict(Counter(case["group"] for case in candidates)),
                "case_ids": [case["case_id"] for case in candidates],
                "definition": "Accounts/phones returned when no target account is labelled. Review candidates, not automatically false positives."}}


def summarize(payload, manifest=None):
    if isinstance(payload, list):
        payload = {"cases": payload}
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError("Evaluator output must contain a cases array")
    raw_rows = payload["cases"]
    identifiers, expected, unknown, selection_source, warnings = _selection(payload, manifest, raw_rows)
    indexed = defaultdict(list)
    invalid_rows = 0
    for row in raw_rows:
        if not isinstance(row, dict) or not isinstance(row.get("case_id"), str) or not row["case_id"]:
            invalid_rows += 1
            continue
        indexed[row["case_id"]].append(row)
    selected_set = set(identifiers)
    extras = sorted(set(indexed) - selected_set)
    if extras:
        warnings.append("Results outside the explicit selection were excluded from quality metrics.")
    if invalid_rows:
        warnings.append("Result rows without a valid case ID were excluded from quality metrics.")
    cases, failures = [], {kind: Counter() for kind in ("resource", "provider", "processing", "invalid_response")}
    for identifier in [*identifiers, *([None] * unknown)]:
        matches = indexed.get(identifier, [])
        row = matches[0] if len(matches) == 1 else None
        frozen = expected.get(identifier, {})
        frozen_truth = _truth(frozen)
        truth = frozen_truth if frozen_truth["label"] is not None else _truth(row or {})
        group = _group(truth["label"])
        conflict = "duplicate_result_rows" if len(matches) > 1 else None
        if row and frozen:
            if "text" in frozen and frozen["text"] != row.get("text"):
                conflict = "text_differs_from_frozen_case"
            if frozen_truth["label"] is not None and _truth(row) != frozen_truth:
                conflict = "truth_differs_from_frozen_case"
        status = row.get("status", "unknown") if row else "duplicate_result_rows" if matches else "unrecorded"
        category, reason = _execution_failure(row or {})
        if category:
            failures[category][reason] += 1
        case = {"case_id": identifier, "label": truth["label"], "group": group,
                "expected_account": truth["account"], "expected_account_normalized": _normalize(truth["account"]),
                "result_recorded": bool(matches), "status": status, "conflict": conflict,
                "completed": bool(row and status == "completed"),
                "seconds": row.get("seconds") if row and _number(row.get("seconds")) else None,
                "failure_category": category, "failure_reason": reason, "errors": []}
        if group == "unknown":
            case["errors"].append("unknown_expected_label")
        for system in ("rules", "ai"):
            value, validation_error = _response(row.get(system) if row else None)
            blocked = conflict or (reason if system == "ai" and category else None)
            if system == "ai" and status != "completed":
                blocked = blocked or "status_" + str(status)
            valid = value is not None and not blocked
            flagged = value["verdict"] in {"scam", "suspicious"} if valid else None
            primary = (not flagged if group == "legit" else value["reporter_is_victim"] if group == "victim"
                       else flagged if group == "scam" else None) if valid else None
            extracted = sorted({_normalize(item) for item in value["indicators"]["accounts"] + value["indicators"]["phones"]
                                if _normalize(item)}) if valid else []
            account_found = case["expected_account_normalized"] in extracted if valid and case["expected_account_normalized"] else None
            case[system] = {"valid_response": valid, "unavailable_reason": blocked or validation_error,
                            "verdict": value["verdict"] if valid else None,
                            "reporter_is_victim": value["reporter_is_victim"] if valid else None,
                            "flagged": flagged, "primary_success": primary,
                            "extracted_identifiers": extracted, "account_found": account_found,
                            "unexpected_indicator_candidates": extracted if truth["account"] is None else []}
            if not valid:
                case["errors"].append(system + ": " + str(blocked or validation_error))
                if system == "ai" and row and status == "completed" and not blocked:
                    failures["invalid_response"][validation_error] += 1
            elif primary is False:
                case["errors"].append(system + ": " + ("false_alert_on_legit" if group == "legit" else
                                      "victim_not_recognized" if group == "victim" else "scam_not_flagged"))
            if account_found is False:
                case["errors"].append(system + ": target_account_missing")
            if case[system]["unexpected_indicator_candidates"]:
                case["errors"].append(system + ": unexpected_indicator_candidates_require_review")
        cases.append(case)
    valid_pair = [case for case in cases if case["rules"]["valid_response"] and case["ai"]["valid_response"] and case["group"] != "unknown"]
    pair_counts = Counter((case["rules"]["primary_success"], case["ai"]["primary_success"]) for case in valid_pair)
    provenance = {key: deepcopy(payload.get(key)) for key in
                  ("model", "evaluation_signature", "input_scope", "prompt_hashes", "policy_files", "corpus_sha256", "provenance")
                  if key in payload}
    provenance.setdefault("prompt_hashes", None)
    return {"scope": "Labelled corpus only; not real-world fraud accuracy or proof of production impact.",
            "selection_source": selection_source, "warnings": warnings,
            "label_counts": dict(Counter(str(case["label"]) if case["label"] is not None else "unknown" for case in cases)),
            "coverage": {"selected": len(cases), "result_rows": len(raw_rows),
                         "recorded_selected": sum(case["result_recorded"] for case in cases),
                         "completed_selected": sum(case["completed"] for case in cases),
                         "valid_ai_responses": sum(case["ai"]["valid_response"] for case in cases),
                         "valid_rule_responses": sum(case["rules"]["valid_response"] for case in cases),
                         "unrecorded_selected": sum(not case["result_recorded"] for case in cases),
                         "unknown_unrecorded_identities": unknown,
                         "status_counts": dict(Counter(case["status"] for case in cases)),
                         "duplicate_selected_ids": [identifier for identifier in identifiers if len(indexed[identifier]) > 1],
                         "unselected_result_ids": extras, "invalid_result_rows": invalid_rows},
            "systems": {system: _system_summary(cases, system) for system in ("rules", "ai")},
            "paired_primary_task": {"valid_pairs": len(valid_pair), "both_success": pair_counts[(True, True)],
                                    "ai_only_success": pair_counts[(False, True)], "rules_only_success": pair_counts[(True, False)],
                                    "neither_success": pair_counts[(False, False)]},
            "failures": {kind: dict(counts) for kind, counts in failures.items()},
            "latency": {"definition": "Recorded per-case wall time, including retries; not service latency at production scale.",
                        "attempted": _latency([case["seconds"] for case in cases if case["status"] not in {"unrecorded", "unattempted", "duplicate_result_rows"}]),
                        "valid_ai": _latency([case["seconds"] for case in cases if case["ai"]["valid_response"]])},
            "usage": _usage(payload, raw_rows), "provenance": provenance, "cases": cases}


def _cell(value):
    return str(value if value is not None else "unknown").replace("|", "\\|").replace("\n", " ")


def _ratio(metric):
    return f"{metric['count']}/{metric['denominator']}" if metric["denominator"] else "not evaluable (0 cases)"


def markdown_report(summary):
    coverage, systems = summary["coverage"], summary["systems"]
    lines = ["# Shield evaluation report", "", summary["scope"], "",
             "Unavailable responses are never counted as a success or as an observed false alert. All-selected success counts include them in the denominator; valid-response rates are shown separately.", "",
             "## Coverage", "", "| Measure | Count |", "|---|---:|",
             *[f"| {label} | {coverage[key]} |" for label, key in (
                 ("All selected", "selected"), ("Selected IDs with a result row", "recorded_selected"),
                 ("Terminal completed selected cases", "completed_selected"), ("Valid AI responses", "valid_ai_responses"),
                 ("Valid rule responses", "valid_rule_responses"), ("Selected cases with no result row", "unrecorded_selected"))],
             "", "## Task outcomes", "", "| Task | Rules success / all selected | AI success / all selected | Rules success / valid | AI success / valid |",
             "|---|---:|---:|---:|---:|"]
    for group, label in (("scam", "Scam flagged (scam or suspicious)"), ("legit", "Legitimate message not flagged"),
                         ("victim", "Victim recognized")):
        rules, ai = (systems[system]["groups"][group] for system in ("rules", "ai"))
        lines.append(f"| {label} | {_ratio(rules['success_all_selected'])} | {_ratio(ai['success_all_selected'])} | {_ratio(rules['success_among_valid'])} | {_ratio(ai['success_among_valid'])} |")
    rules, ai = (systems[system]["target_account_extraction"] for system in ("rules", "ai"))
    lines.append(f"| Expected account found | {_ratio(rules['found_all_selected'])} | {_ratio(ai['found_all_selected'])} | {_ratio(rules['found_among_valid'])} | {_ratio(ai['found_among_valid'])} |")
    lines.extend(["", "Observed false alerts on legitimate messages: " + "; ".join(
        f"{system}: {_ratio(systems[system]['groups']['legit']['false_alerts_among_valid'])} valid responses" for system in ("rules", "ai")) + ".",
        "", "Account extraction checks the labelled target only; it does not measure precision of every extracted identifier.",
        "", "Indicator candidates in cases with no labelled target (manual review required): " + "; ".join(
            f"{system}: {_ratio(systems[system]['unexpected_indicator_candidates']['cases_with_candidates_among_valid'])} valid no-target responses"
            for system in ("rules", "ai")) + ". These are not automatically false extractions.",
        "", "## Paired comparison", "", "Both systems returned valid responses on " + str(summary["paired_primary_task"]["valid_pairs"]) + " labelled cases.",
        "", "```json", json.dumps(summary["paired_primary_task"], ensure_ascii=False, indent=2), "```",
        "", "## Failures and resources", "", "```json", json.dumps(summary["failures"], ensure_ascii=False, indent=2), "```",
        "", "Case wall-time samples (including retries):", "", "```json", json.dumps(summary["latency"], ensure_ascii=False, indent=2), "```",
        "", "Token usage is observed metadata; missing metadata is not zero spend. Monetary cost is **unknown** without verified pricing.",
        "", "```json", json.dumps(summary["usage"], ensure_ascii=False, indent=2), "```",
        "", "## Per-case errors and review candidates", "", "| Case | Label | Status | Issues |", "|---|---|---|---|"])
    errors = [case for case in summary["cases"] if case["errors"]]
    lines.extend(f"| {_cell(case['case_id'])} | {_cell(case['label'])} | {_cell(case['status'])} | {_cell('; '.join(case['errors']))} |" for case in errors)
    if not errors:
        lines.append("| — | — | — | No per-case errors in the selected results. |")
    lines.extend(["", "## Provenance and limits", "", "```json", json.dumps(summary["provenance"], ensure_ascii=False, indent=2), "```",
                  "", "Selection source: " + summary["selection_source"] + ". No claim of a blind experiment is inferred from a file hash.",
                  "", *["- " + warning for warning in summary["warnings"]]])
    return "\n".join(lines).rstrip() + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="JSON output from the Shield evaluator")
    parser.add_argument("--manifest", type=Path, help="Frozen JSON array of labelled cases or explicit selected IDs")
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    raw = args.input.read_bytes()
    payload = json.loads(raw.decode("utf-8-sig"))
    frozen = args.manifest.read_bytes() if args.manifest else None
    summary = summarize(payload, json.loads(frozen.decode("utf-8-sig")) if frozen is not None else None)
    summary["provenance"].update(input_file=str(args.input), input_file_sha256=hashlib.sha256(raw).hexdigest(),
                                 manifest_file=str(args.manifest) if args.manifest else None,
                                 manifest_file_sha256=hashlib.sha256(frozen).hexdigest() if frozen is not None else None)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = args.output_dir / "shield-summary.json"
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.output_dir / "shield-report.md").write_text(markdown_report(summary), encoding="utf-8")
    print(json.dumps({"summary": str(output), "selected": summary["coverage"]["selected"],
                      "valid_ai": summary["coverage"]["valid_ai_responses"], "cost": "unknown"}, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    main()
