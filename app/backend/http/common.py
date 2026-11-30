import json


def times_reported(tools, ids, as_of="9999", *, suspicious_only=False):
    ids = sorted({x for x in ids if x})
    if not ids:
        return 0
    verdict_filter = " AND analysis::jsonb->>'verdict' IN ('scam','suspicious')" if suspicious_only else ""
    with tools.lock:
        return tools.db.raw.execute(
            "SELECT COUNT(*) FROM reports WHERE reported_at <= %s" + verdict_filter + " AND ((analysis::jsonb->'indicators'->'accounts') ?| %s "
            "OR (analysis::jsonb->'indicators'->'phones') ?| %s)", (as_of, ids, ids)).fetchone()[0]


def alert_row(r):
    r = dict(r)
    r["signals"], r["app_ids"] = json.loads(r["signals"]), json.loads(r["app_ids"])
    r["conf"] = r["case_conf"] if r["case_conf"] is not None else r["confidence"]
    return r
