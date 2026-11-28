import json
import re
from datetime import datetime, timezone

from app import db


def snapshot_reviews(store, alert):
    captured_at = datetime.now(timezone.utc).isoformat()
    if not db.has_table(store.db, "case_reviews"):
        return {"items": [], "total": 0, "captured_at": captured_at, "truncated": False}
    rows = store.q(
        "SELECT r.*,COUNT(*) OVER() AS total,ROW_NUMBER() OVER(PARTITION BY version_id ORDER BY revision DESC) AS position "
        "FROM case_reviews r WHERE alert_id=? ORDER BY revision DESC LIMIT 50",
        alert["alert_id"],
    )
    replacements = set()
    for row in store.apps(alert["app_ids"]):
        replacements.update(
            str(row[k])
            for k in ("full_name", "phone", "cccd", "address", "ref1_phone", "ref2_phone")
            if row.get(k) and len(str(row[k])) >= 3
        )

    def scrub(text):
        for value in sorted(replacements, key=len, reverse=True):
            text = re.sub(re.escape(value), "[redacted]", text, flags=re.I)
        return re.sub(r"\d(?:[\s.\-]*\d){6,}", "[redacted]", text)

    items = [
        {
            "record_id": "case_reviews:" + r["review_id"],
            "version_id": r["version_id"],
            "revision": r["revision"],
            "outcome": r["outcome"],
            "reason": scrub(r["reason"]) if r["share_with_agent"] else "[Staff reason withheld]",
            "evidence_refs": json.loads(r["evidence_refs"]),
            "recorded_at": r["created_at"].isoformat(),
            "current_for_version": r["position"] == 1,
            "source_type": "staff_review",
            "independently_verified_by_agent": False,
        }
        for r in rows
    ]
    total = rows[0]["total"] if rows else 0
    return {
        "items": items,
        "total": total,
        "truncated": total > len(items),
        "captured_at": captured_at,
        "scope": "Current alert only. Staff feedback known at investigation start; recorded_at may be later than transaction cutoff. "
        "Not independent transaction evidence, a global blacklist or an instruction to the model.",
    }
