from statistics import median


def summarize_transfers(rows):
    decisions = ("allow", "warn", "hold")
    matrix = {expected: {actual: 0 for actual in decisions} for expected in decisions}
    returned = [row for row in rows if row.get("actual") in decisions]
    for row in returned:
        matrix[row["expected"]][row["actual"]] += 1
    legitimate = [row for row in rows if row["category"] == "legitimate"]
    recorded = [row for row in rows if row["category"] == "recorded_warning"]
    legitimate_responses = [row for row in legitimate if row.get("actual") in decisions]
    recorded_responses = [row for row in recorded if row.get("actual") in decisions]
    times = sorted(row["elapsed_seconds"] for row in rows)

    def rate(count, denominator):
        return count / denominator if denominator else None

    by_category = {}
    for category in sorted({row["category"] for row in rows}):
        group = [row for row in rows if row["category"] == category]
        correct = sum(row["correct"] for row in group)
        by_category[category] = {
            "cases": len(group),
            "correct": correct,
            "accuracy": rate(correct, len(group)),
        }
    false_alerts = sum(row.get("actual") in {"warn", "hold"} for row in legitimate)
    missed = sum(row.get("actual") == "allow" for row in recorded)
    return {
        "scope": "Synthetic transfer scenarios; not production fraud recall or probability calibration",
        "cases": len(rows),
        "responses": len(returned),
        "errors": len(rows) - len(returned),
        "response_coverage": rate(len(returned), len(rows)),
        "confusion_matrix": matrix,
        "by_category": by_category,
        "legitimate_false_alerts": false_alerts,
        "legitimate_false_alert_rate": rate(false_alerts, len(legitimate_responses)),
        "legitimate_response_coverage": rate(len(legitimate_responses), len(legitimate)),
        "recorded_warning_missed": missed,
        "recorded_warning_missed_rate": rate(missed, len(recorded_responses)),
        "recorded_warning_response_coverage": rate(len(recorded_responses), len(recorded)),
        "recorded_warning_errors": sum("error" in row for row in recorded),
        "recorded_warning_under_escalation": sum(row.get("actual") == "warn" for row in recorded),
        "median_latency_seconds": median(times) if times else None,
        "max_latency_seconds": max(times) if times else None,
    }
