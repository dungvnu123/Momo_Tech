"""Latest Agent results awaiting staff verification, separate from rule/demo cases."""

BASE = """WITH latest AS (
    SELECT DISTINCT ON (v.alert_id) v.version_id,v.alert_id,v.created_at,
           COALESCE(v.body::jsonb->>'mode','mock') AS mode,v.body::jsonb->>'status' AS status,
           v.body::jsonb->>'verdict' AS verdict,v.body::jsonb->>'summary' AS summary
    FROM case_versions v JOIN cases c ON c.alert_id=v.alert_id
    ORDER BY v.alert_id,(v.version_id=COALESCE(c.body::jsonb->>'version_id','')) DESC,v.created_at DESC,v.version_id DESC
), queue AS (
    SELECT l.*,a.title,(SELECT outcome FROM case_reviews r WHERE r.version_id=l.version_id
        ORDER BY r.revision DESC LIMIT 1) AS review_outcome
    FROM latest l JOIN alerts a ON a.alert_id=l.alert_id
) """
AI = "mode='deepseek' AND status='completed'"
PENDING = "(review_outcome IS NULL OR review_outcome='needs_information')"


def review_queue(store, *, pending_only=True, limit=20, offset=0):
    counts = store.q(
        BASE
        + f"""SELECT
        COUNT(*) FILTER (WHERE {AI}) AS ai_completed,
        COUNT(*) FILTER (WHERE {AI} AND {PENDING}) AS pending,
        COUNT(*) FILTER (WHERE mode='mock') AS demo_only FROM queue"""
    )[0]
    condition = AI + (" AND " + PENDING if pending_only else "")
    rows = store.q(
        BASE
        + f"SELECT * FROM queue WHERE {condition} ORDER BY created_at DESC,version_id DESC LIMIT ? OFFSET ?",
        limit + 1,
        offset,
    )
    return {
        "counts": counts,
        "items": [{**row, "created_at": row["created_at"].isoformat()} for row in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
    }
