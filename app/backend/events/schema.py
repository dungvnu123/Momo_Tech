from app import db

MIGRATION_LOCK = 4207_0001   # khoá advisory riêng cho migrate


def m001_realtime_base(store):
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
    store.run("""CREATE TABLE IF NOT EXISTS idempotency_requests (
        phone TEXT NOT NULL, operation TEXT NOT NULL, key TEXT NOT NULL, request_hash TEXT NOT NULL,
        response TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(phone, operation, key)
    )""")


def m004_transfer_intents(store):
    store.run("""CREATE TABLE IF NOT EXISTS transfer_intents (
        intent_id TEXT PRIMARY KEY, phone TEXT NOT NULL, request_hash TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', transfer_id TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL
    )""")


def m005_case_verification(store):
    from app.backend.cases.migration import migrate_reviews
    migrate_reviews(store)



def m006_investigation_runs(store):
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


def m007_workflow_and_knowledge(store):
    store.run("""CREATE TABLE IF NOT EXISTS case_workflow (
        alert_id TEXT PRIMARY KEY, status TEXT NOT NULL CHECK (status IN ('open','in_review','needs_information','closed')),
        assignee TEXT, version INTEGER NOT NULL, updated_by TEXT NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    store.run("""CREATE TABLE IF NOT EXISTS case_workflow_history (
        id BIGSERIAL PRIMARY KEY, alert_id TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL, assignee TEXT,
        reason TEXT, actor TEXT NOT NULL, at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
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


def m008_customer_chat(store):
    from app.backend.chat.schema import migrate_chat
    migrate_chat(store)


def m009_roles_runs_audit(store):
    if db.has_table(store.db, "staff_users"):
        store.run("ALTER TABLE staff_users DROP CONSTRAINT IF EXISTS staff_users_role_check")
        store.run("ALTER TABLE staff_users ADD CONSTRAINT staff_users_role_check "
                  "CHECK (role IN ('viewer','investigator','reviewer','admin'))")
    store.run("ALTER TABLE investigation_runs ADD COLUMN IF NOT EXISTS version_id TEXT")
    store.run("ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS actor_id TEXT")


def m010_proactive_warnings(store):
    store.run("""CREATE TABLE IF NOT EXISTS proactive_warnings (
        phone TEXT NOT NULL, indicator TEXT NOT NULL, sent_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(phone, indicator)
    )""")


def m011_what_if_runs(store):
    store.run("ALTER TABLE investigation_runs ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'investigation'")
    store.run("ALTER TABLE investigation_runs ADD COLUMN IF NOT EXISTS drop_family TEXT")
    store.run("ALTER TABLE investigation_runs ADD COLUMN IF NOT EXISTS base_version_id TEXT")
    store.run("ALTER TABLE investigation_runs ADD COLUMN IF NOT EXISTS as_of TEXT")
    store.run("ALTER TABLE investigation_runs ADD COLUMN IF NOT EXISTS input_snapshot TEXT")
    store.run("DROP INDEX IF EXISTS investigation_runs_one_running")
    store.run("CREATE UNIQUE INDEX IF NOT EXISTS investigation_runs_one_running_kind ON investigation_runs "
              "(alert_id, kind, COALESCE(drop_family, ''), COALESCE(base_version_id, '')) WHERE status='running'")


MIGRATIONS = [(1, m001_realtime_base), (2, m002_recipient_scope), (3, m003_idempotency),
              (4, m004_transfer_intents), (5, m005_case_verification), (6, m006_investigation_runs),
              (7, m007_workflow_and_knowledge), (8, m008_customer_chat), (9, m009_roles_runs_audit),
              (10, m010_proactive_warnings), (11, m011_what_if_runs)]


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
