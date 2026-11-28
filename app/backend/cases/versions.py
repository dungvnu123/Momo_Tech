import hashlib
import json
from uuid import uuid4

from app import db


def save_version(store, alert_id, case):
    if not db.has_table(store.db, "case_versions"):
        return
    body = json.dumps(
        {k: v for k, v in case.items() if k != "version_id"}, ensure_ascii=False, sort_keys=True
    )
    key = case.get("run_id") or hashlib.sha256(body.encode()).hexdigest()
    store.run(
        "INSERT INTO case_versions(version_id,alert_id,run_key,body) VALUES (?,?,?,?) "
        "ON CONFLICT(alert_id,run_key) DO NOTHING",
        uuid4().hex,
        alert_id,
        key,
        body,
    )
    row = store.q(
        "SELECT version_id,body FROM case_versions WHERE alert_id=? AND run_key=?", alert_id, key
    )[0]
    if row["body"] != body:
        raise ValueError("A saved Agent run is immutable; create a new run for a new result")
    case["version_id"] = row["version_id"]


def list_versions(store, alert_id, limit=20, offset=0):
    rows = store.q(
        "SELECT version_id,body,created_at FROM case_versions WHERE alert_id=? "
        "ORDER BY created_at DESC,version_id DESC LIMIT ? OFFSET ?",
        alert_id,
        limit + 1,
        offset,
    )
    return {
        "items": [
            {
                "version_id": r["version_id"],
                "created_at": r["created_at"].isoformat(),
                "mode": json.loads(r["body"]).get("mode", "mock"),
                "verdict": json.loads(r["body"]).get("verdict"),
                "summary": json.loads(r["body"]).get("summary", ""),
            }
            for r in rows[:limit]
        ],
        "next_offset": offset + limit if len(rows) > limit else None,
    }
