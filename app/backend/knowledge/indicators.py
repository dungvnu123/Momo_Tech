"""Kho chỉ báo: tài khoản/ví/SĐT/URL rút từ tin báo, kèm nguồn và trạng thái xác minh của NGƯỜI.

Ba lớp tách riêng: tin báo (nguồn) · suy luận AI · xác minh của nhân viên. "Nhiều người báo" không tự thành "đã xác minh".
Khoá chỉ báo:
  account:bank:<NH>:<số> / account:momo:<sđt> / ... — định danh chuẩn (có ngân hàng) từ phân tích AI;
  number:<số> / phone:<sđt> / url:<url>                — tin báo cũ chỉ có dãy số, CHƯA rõ ngân hàng.
Trạng thái: unverified (mặc định) · verified · rejected (bác bỏ) · expired (hết hiệu lực).
rejected/expired → lần tra cứu sau KHÔNG còn tính tin báo của chỉ báo đó.
"""

import base64
import json

from fastapi import HTTPException

from app import db

STATUSES = ("unverified", "verified", "rejected", "expired")
INACTIVE = ("rejected", "expired")

_INDICATORS = """
WITH ind AS (
  SELECT r.report_id, r.reported_at, k AS indicator FROM reports r,
         jsonb_array_elements_text(COALESCE(r.analysis::jsonb->'canonical_indicators', '[]'::jsonb)) k
  WHERE r.analysis::jsonb->>'verdict' IN ('scam','suspicious')
  UNION ALL
  SELECT r.report_id, r.reported_at, p || v FROM reports r,
         LATERAL (VALUES ('number:', 'accounts'), ('phone:', 'phones'), ('url:', 'urls')) g(p, f),
         jsonb_array_elements_text(COALESCE(r.analysis::jsonb->'indicators'->g.f, '[]'::jsonb)) v
  WHERE r.analysis::jsonb->>'verdict' IN ('scam','suspicious') AND NOT jsonb_exists(r.analysis::jsonb, 'canonical_indicators')
)
SELECT ind.indicator, COUNT(DISTINCT ind.report_id)::int AS n_reports, MIN(ind.reported_at) AS first_seen,
       MAX(ind.reported_at) AS last_seen, COALESCE(s.status, 'unverified') AS status, COALESCE(s.version, 0) AS version,
       s.updated_by, s.updated_at::text AS updated_at
FROM ind LEFT JOIN indicator_status s ON s.indicator = ind.indicator
GROUP BY ind.indicator, s.status, s.version, s.updated_by, s.updated_at
"""


def search(store, q="", status="", cursor="", limit=50):
    """Mới thấy gần đây trước; phân trang theo (last_seen, indicator) — ổn định khi có tin báo mới."""
    where, params = ["TRUE"], []
    if q:
        where.append("indicator ILIKE ?"); params.append(f"%{q}%")
    if status:
        where.append("status = ?"); params.append(status)
    if cursor:
        try:
            last_seen, indicator = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        except Exception:
            raise HTTPException(422, "cursor không hợp lệ") from None
        where.append("(last_seen, indicator) < (?, ?)"); params += [last_seen, indicator]
    rows = store.q(f"SELECT * FROM ({_INDICATORS}) x WHERE {' AND '.join(where)} ORDER BY last_seen DESC, indicator DESC LIMIT ?",
                   *params, limit + 1)
    more, rows = len(rows) > limit, rows[:limit]
    for r in rows:
        r["scope"] = "exact" if r["indicator"].startswith("account:") else "unscoped"   # unscoped = chưa rõ ngân hàng
    nxt = base64.urlsafe_b64encode(json.dumps([rows[-1]["last_seen"], rows[-1]["indicator"]]).encode()).decode() \
        if more and rows else None
    return {"items": rows, "has_more": more, "next_cursor": nxt}


def detail(store, indicator):
    rows = store.q(f"SELECT * FROM ({_INDICATORS}) x WHERE indicator=?", indicator)
    if not rows:
        raise HTTPException(404, "Không thấy chỉ báo")
    history = store.q("SELECT status, reason, actor, at::text AS at FROM indicator_reviews WHERE indicator=? ORDER BY id DESC",
                      indicator)
    return {**rows[0], "history": history}


def review(store, who, indicator, status, reason, expected_version):
    if status not in STATUSES:
        raise HTTPException(422, "Trạng thái không hợp lệ")
    if not reason.strip():
        raise HTTPException(422, "Cần ghi lý do")
    detail(store, indicator)   # 404 nếu không có tin báo nào nêu chỉ báo này
    from app.backend.cases.workflow import audit
    with store.transaction():
        row = store.q("SELECT version FROM indicator_status WHERE indicator=? FOR UPDATE", indicator)
        version = row[0]["version"] if row else 0
        if version != expected_version:
            raise HTTPException(409, "Chỉ báo vừa được người khác cập nhật — tải lại rồi thử")
        if row:
            store.run("UPDATE indicator_status SET status=?, version=?, updated_by=?, updated_at=now() WHERE indicator=?",
                      status, version + 1, who["user"], indicator)
        elif not store.q("INSERT INTO indicator_status (indicator, status, version, updated_by) VALUES (?,?,1,?) "
                         "ON CONFLICT DO NOTHING RETURNING indicator", indicator, status, who["user"]):
            raise HTTPException(409, "Chỉ báo vừa được người khác cập nhật — tải lại rồi thử")
        store.run("INSERT INTO indicator_reviews (indicator, status, reason, actor) VALUES (?,?,?,?)",
                  indicator, status, reason.strip(), who["user"])
        warned = 0
        if status == "verified":
            from .warnings import warn_customers
            warned = warn_customers(store, indicator)
        audit(store, who, "indicator.review", indicator, status=status, reason=reason.strip(), warned_customers=warned)
    return {**detail(store, indicator), "warned_customers": warned}


def statuses(store, keys):
    """{khoá: trạng thái} cho các khoá đã có người xác minh; khoá chưa ai xét = unverified (không có trong dict)."""
    keys = [k for k in keys if k]
    if not keys or not db.has_table(store.db, "indicator_status"):
        return {}
    return {r["indicator"]: r["status"] for r in store.q("SELECT indicator, status FROM indicator_status WHERE indicator = ANY(?)",
                                                         keys)}
