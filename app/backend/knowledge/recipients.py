import json
from app import db
from app.graph.normalize import account


def related_case_count(store, kind, bank, number):
    if not db.has_table(store.db, "ai_case_recipients"):
        return 0
    key = account(kind, bank, number)
    return store.q(
        "SELECT COUNT(*) AS n FROM ai_case_recipients WHERE recipient_key=? "
        "AND mode='deepseek' AND assessment::jsonb->>'level'='suspicious'",
        key,
    )[0]["n"]


def indicator_states(store, kind, bank, number):
    """(trạng thái khoá chuẩn có ngân hàng, trạng thái khoá dãy số chưa rõ ngân hàng) — 'unverified' nếu chưa ai xét."""
    from .indicators import statuses
    exact, loose = account(kind, bank, number), "number:" + number
    found = statuses(store, [exact, loose])
    return found.get(exact, "unverified"), found.get(loose, "unverified")


def recipient_reports(store, kind, bank, number, as_of, *, current_status=True):
    """Count scoped reports; historical checks can exclude present-day review state."""
    key = account(kind, bank, number)
    from .indicators import INACTIVE
    exact_state, loose_state = indicator_states(store, kind, bank, number) if current_status else ("unverified", "unverified")
    exact = store.q(
        "SELECT COUNT(*) AS n FROM reports WHERE reported_at<=? AND analysis::jsonb->>'verdict' IN ('scam','suspicious') AND "
        "COALESCE(analysis::jsonb->'canonical_indicators','[]'::jsonb) @> ?::jsonb",
        as_of,
        json.dumps([key]),
    )[0]["n"]
    loose = store.q(
        "SELECT COUNT(*) AS n FROM reports WHERE reported_at<=? AND analysis::jsonb->>'verdict' IN ('scam','suspicious') AND NOT jsonb_exists(analysis::jsonb,'canonical_indicators') "
        "AND (COALESCE(analysis::jsonb->'indicators'->'accounts','[]'::jsonb) @> ?::jsonb "
        "OR COALESCE(analysis::jsonb->'indicators'->'phones','[]'::jsonb) @> ?::jsonb)",
        as_of,
        json.dumps([number]),
        json.dumps([number]),
    )[0]["n"]
    # nhân viên đã bác bỏ / cho hết hiệu lực → tin báo đó không còn tác động tới lần tra cứu sau
    return (0 if exact_state in INACTIVE else exact), (0 if loose_state in INACTIVE else loose)


def recipient_filter(kind, bank, number):
    """Điều kiện SQL khớp ĐÚNG 1 người nhận (loại + ngân hàng + số) trên bảng có cột to_type/to_bank/to_id.
    Cùng số ở ACB và VCB là 2 người nhận khác nhau. Sai định dạng → ValueError (từ normalize.account)."""
    key = account(kind, bank, number)
    if kind == "momo_wallet":
        return "to_type='momo_wallet' AND to_id=?", [key.rsplit(":", 1)[1]]
    _, _, bank, number = key.split(":")
    return "to_type='bank' AND upper(to_bank)=? AND to_id=?", [bank, number]


def contact_key(kind, bank, number):
    """Khoá danh bạ: ví MoMo theo SĐT (như danh bạ điện thoại), tài khoản ngân hàng theo khoá canonical có ngân hàng."""
    key = account(kind, bank, number)
    return key.rsplit(":", 1)[1] if kind == "momo_wallet" else key


RECIPIENT_FLAGS = """
DROP TABLE IF EXISTS simo_list;
CREATE TABLE simo_list AS
SELECT DISTINCT to_type, upper(to_bank) AS to_bank, to_id FROM transfers WHERE simo_flag='True';
ALTER TABLE simo_list ADD PRIMARY KEY (to_type, to_bank, to_id);
DROP TABLE IF EXISTS ring_accounts;
CREATE TABLE ring_accounts AS
SELECT t.to_type, upper(t.to_bank) AS to_bank, t.to_id, c.cid, c.verdict, COUNT(DISTINCT a.app_id)::int AS n_senders
FROM cases c, jsonb_array_elements_text(c.members::jsonb || c.victims::jsonb) m(app_id)
JOIN apps a ON a.app_id = m.app_id JOIN transfers t ON t.from_wallet = a.phone
WHERE c.verdict <> 'benign' AND t.to_name <> upper(a.full_name)
GROUP BY 1, 2, 3, 4, 5 HAVING COUNT(DISTINCT a.app_id) >= 2;
CREATE INDEX ON ring_accounts (to_id)
"""


def rebuild_recipient_flags(store):
    """SIMO giả lập (bản thật: tra API SIMO của NHNN) + tài khoản nhận của đường dây đã điều tra (nhận tiền khác tên
    từ ≥ 2 hồ sơ của cùng 1 vụ). Bảng dẫn xuất từ transfers/cases → dựng lại được bất cứ lúc nào, có ngân hàng."""
    for statement in filter(str.strip, RECIPIENT_FLAGS.split(";")):
        store.run(statement)
