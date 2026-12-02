import json


def times_reported(tools, ids, as_of="9999", *, suspicious_only=False):
    ids = sorted({x for x in ids if x})
    if not ids:
        return 0
    verdict_filter = (" AND analysis::jsonb->>'verdict' IN ('scam','suspicious')" if suspicious_only
                      else " AND (analysis::jsonb->>'verdict') IS DISTINCT FROM 'inconclusive'")
    with tools.lock:
        return tools.db.raw.execute(
            "SELECT COUNT(*) FROM reports WHERE reported_at <= %s" + verdict_filter + " AND ((analysis::jsonb->'indicators'->'accounts') ?| %s "
            "OR (analysis::jsonb->'indicators'->'phones') ?| %s)", (as_of, ids, ids)).fetchone()[0]


def report_history_count(tools, analysis):
    """Qualified reports must match by key; legacy reports only attest to a repeated number."""
    fields = analysis["indicators"]
    numbers = sorted(set(fields["accounts"] + fields["phones"]))
    if not numbers:
        return 0
    keys = [key for key in analysis.get("canonical_indicators", []) if key.startswith(("account:", "phone:"))]
    with tools.lock:
        return tools.db.raw.execute(
            "SELECT COUNT(*) FROM reports WHERE (analysis::jsonb->>'verdict') IS DISTINCT FROM 'inconclusive' "
            "AND ((analysis::jsonb->'canonical_indicators') ?| %s OR "
            "(NOT jsonb_exists(analysis::jsonb,'canonical_indicators') AND "
            "((analysis::jsonb->'indicators'->'accounts') ?| %s OR (analysis::jsonb->'indicators'->'phones') ?| %s)))",
            (keys, numbers, numbers),
        ).fetchone()[0]


def alert_row(r):
    r = dict(r)
    r["signals"], r["app_ids"] = json.loads(r["signals"]), json.loads(r["app_ids"])
    r["conf"] = r["case_conf"] if r["case_conf"] is not None else r["confidence"]
    return r
