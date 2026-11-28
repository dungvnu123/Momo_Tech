"""Migration PostgreSQL có phiên bản — chỉ CỘNG thêm, không dựng lại dữ liệu demo (reset demo là việc của build.py).

Mỗi migration chạy đúng 1 lần, ghi vào `schema_migrations`; tất cả trong 1 transaction có khoá advisory nên nhiều
tiến trình khởi động cùng lúc không chạy chồng. Thêm thay đổi schema = thêm 1 hàm vào cuối MIGRATIONS, không sửa hàm cũ.

Chạy tay (không cần bật server):  uv run python -m app.backend.events.schema
"""

from app import db

MIGRATION_LOCK = 4207_0001   # khoá advisory riêng cho migrate


def m001_realtime_base(store):
    """Outbox ai_events, cột ngữ cảnh, index cho luồng AI trực tiếp, liên kết người nhận ↔ case AI."""
    store.run("ALTER TABLE khach_loans ADD COLUMN IF NOT EXISTS app_id TEXT")
    store.run("ALTER TABLE khach_transfers ADD COLUMN IF NOT EXISTS app_id TEXT")
    store.run("ALTER TABLE khach_transfers ADD COLUMN IF NOT EXISTS loan_id INTEGER")
    store.run("ALTER TABLE khach_transfers ADD COLUMN IF NOT EXISTS context TEXT DEFAULT '{}'")
    store.run("ALTER TABLE khach_inbox ADD COLUMN IF NOT EXISTS report_id TEXT")
    store.run("ALTER TABLE alerts ADD COLUMN IF NOT EXISTS context TEXT DEFAULT '{}'")
    store.run("""CREATE TABLE IF NOT EXISTS ai_events (
        event_id TEXT PRIMARY KEY, kind TEXT NOT NULL, source_id TEXT NOT NULL,
        app_id TEXT NOT NULL, occurred_at TEXT NOT NULL, payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
        available_at TIMESTAMPTZ NOT NULL DEFAULT now(), lease_until TIMESTAMPTZ,
        error_code TEXT, result TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    store.run("CREATE INDEX IF NOT EXISTS ai_events_pending ON ai_events(status, available_at)")
    store.run("ALTER TABLE ai_events ADD COLUMN IF NOT EXISTS sequence BIGSERIAL")
    store.run("CREATE UNIQUE INDEX IF NOT EXISTS ai_events_sequence ON ai_events(sequence)")
    store.run(
        "CREATE INDEX IF NOT EXISTS ai_report_canonical ON reports USING gin ((analysis::jsonb->'canonical_indicators'))"
    )
    columns = db.table_columns(store.db, "apps")
    for column in ("device_id", "ref1_phone", "ref2_phone"):
        if column in columns:
            store.run(f"CREATE INDEX IF NOT EXISTS ai_apps_{column} ON apps({column})")
    store.run("CREATE INDEX IF NOT EXISTS ai_live_loan_time ON khach_loans(phone,disbursed_at)")
    store.run("CREATE INDEX IF NOT EXISTS ai_live_recipient ON khach_transfers(to_type,to_bank,to_id,ts)")
    store.run("""CREATE TABLE IF NOT EXISTS ai_case_recipients (
        alert_id TEXT NOT NULL, recipient_key TEXT NOT NULL, app_ids TEXT NOT NULL,
        assessment TEXT NOT NULL, verification_status TEXT NOT NULL DEFAULT 'unverified',
        mode TEXT NOT NULL, PRIMARY KEY(alert_id, recipient_key)
    )""")


def m002_recipient_scope(store):
    """SIMO/đường dây theo (loại, ngân hàng, số). Bản cũ chỉ có to_id → dựng lại từ nguồn, không đoán ngân hàng."""
    if db.has_table(store.db, "simo_list") and "to_bank" not in db.table_columns(store.db, "simo_list"):
        if all(db.has_table(store.db, t) for t in ("transfers", "cases", "apps")):
            from app.backend.knowledge.recipients import rebuild_recipient_flags
            rebuild_recipient_flags(store)
        else:
            for table in ("simo_list", "ring_accounts"):
                if db.has_table(store.db, table):
                    store.run(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS to_type TEXT")
                    store.run(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS to_bank TEXT")


def m003_idempotency(store):
    """Chống gửi lặp vay/chuyển tiền: 1 key / tài khoản / thao tác; ghi cùng transaction với nghiệp vụ."""
    store.run("""CREATE TABLE IF NOT EXISTS idempotency_requests (
        phone TEXT NOT NULL, operation TEXT NOT NULL, key TEXT NOT NULL, request_hash TEXT NOT NULL,
        response TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(phone, operation, key)
    )""")


def m004_transfer_intents(store):
    """Cảnh báo → xác nhận: nội dung đã được chấm, chỉ thực thi 1 lần, hết hạn sau 15 phút."""
    store.run("""CREATE TABLE IF NOT EXISTS transfer_intents (
        intent_id TEXT PRIMARY KEY, phone TEXT NOT NULL, request_hash TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', transfer_id TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL
    )""")


def m005_investigation_runs(store):
    """Phiên điều tra có run_id + nhật ký sự kiện có thứ tự (SSE nối lại được, xem lại lịch sử các lần điều tra)."""
    store.run("""CREATE TABLE IF NOT EXISTS investigation_runs (
        run_id TEXT PRIMARY KEY, alert_id TEXT NOT NULL, status TEXT NOT NULL, mode TEXT, error_code TEXT, result TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), finished_at TIMESTAMPTZ
    )""")
    store.run("CREATE UNIQUE INDEX IF NOT EXISTS investigation_runs_one_running ON investigation_runs(alert_id) "
              "WHERE status='running'")
    store.run("CREATE INDEX IF NOT EXISTS investigation_runs_alert ON investigation_runs(alert_id, created_at DESC)")
    store.run("""CREATE TABLE IF NOT EXISTS investigation_events (
        run_id TEXT NOT NULL, seq INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(run_id, seq)
    )""")


def m006_review_and_knowledge(store):
    """Nhân viên + vai trò, quy trình vụ việc (version chống ghi đè), review bất biến, audit, trạng thái chỉ báo."""
    store.run("""CREATE TABLE IF NOT EXISTS staff_users (
        username TEXT PRIMARY KEY, display_name TEXT NOT NULL, role TEXT NOT NULL
            CHECK (role IN ('viewer','investigator','reviewer','admin')),
        pw_salt BYTEA NOT NULL, pw_hash BYTEA NOT NULL, active BOOLEAN NOT NULL DEFAULT TRUE
    )""")
    store.run("""CREATE TABLE IF NOT EXISTS case_workflow (
        alert_id TEXT PRIMARY KEY, status TEXT NOT NULL CHECK (status IN ('open','in_review','needs_information','closed')),
        assignee TEXT, version INTEGER NOT NULL, updated_by TEXT NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    store.run("""CREATE TABLE IF NOT EXISTS case_workflow_history (
        id BIGSERIAL PRIMARY KEY, alert_id TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL, assignee TEXT,
        reason TEXT, actor TEXT NOT NULL, at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    store.run("""CREATE TABLE IF NOT EXISTS case_reviews (
        review_id BIGSERIAL PRIMARY KEY, alert_id TEXT NOT NULL, run_id TEXT,
        decision TEXT NOT NULL CHECK (decision IN ('confirmed_risk','false_positive','needs_information')),
        reason TEXT NOT NULL, evidence_ids TEXT NOT NULL DEFAULT '[]', actor TEXT NOT NULL, role TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    store.run("CREATE INDEX IF NOT EXISTS case_reviews_alert ON case_reviews(alert_id, review_id)")
    store.run("""CREATE TABLE IF NOT EXISTS audit_events (
        id BIGSERIAL PRIMARY KEY, actor TEXT NOT NULL, role TEXT NOT NULL, action TEXT NOT NULL, object TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '{}', at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    store.run("""CREATE TABLE IF NOT EXISTS indicator_status (
        indicator TEXT PRIMARY KEY, status TEXT NOT NULL CHECK (status IN ('unverified','verified','rejected','expired')),
        version INTEGER NOT NULL, updated_by TEXT NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    store.run("""CREATE TABLE IF NOT EXISTS indicator_reviews (
        id BIGSERIAL PRIMARY KEY, indicator TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
        actor TEXT NOT NULL, at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")


MIGRATIONS = [(1, m001_realtime_base), (2, m002_recipient_scope), (3, m003_idempotency), (4, m004_transfer_intents),
              (5, m005_investigation_runs), (6, m006_review_and_knowledge)]


def ensure_schema(store):
    if not db.has_table(store.db, "khach_transfers"):
        return False
    with store.transaction():
        store.q("SELECT pg_advisory_xact_lock(?)", MIGRATION_LOCK)
        store.run("""CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
        done = {r["version"] for r in store.q("SELECT version FROM schema_migrations")}
        for version, migrate in MIGRATIONS:
            if version not in done:
                migrate(store)
                store.run("INSERT INTO schema_migrations (version, name) VALUES (?, ?)", version, migrate.__name__)
    return True


if __name__ == "__main__":
    import os
    from app.backend.store import Tools

    tools = Tools(os.environ.get("THIENLA_DB", "thienla.db"))
    if not ensure_schema(tools):
        raise SystemExit("Chưa có dữ liệu nghiệp vụ — chạy build.py (reset demo) trước")
    for row in tools.q("SELECT version, name, applied_at FROM schema_migrations ORDER BY version"):
        print(row["version"], row["name"], row["applied_at"])
