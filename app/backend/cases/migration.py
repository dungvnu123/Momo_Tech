def migrate_reviews(store):
    store.run("""CREATE TABLE staff_users (
        user_id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('viewer','reviewer','admin')),
        password_salt BYTEA NOT NULL, password_hash BYTEA NOT NULL,
        active BOOLEAN NOT NULL DEFAULT TRUE, session_version INT NOT NULL DEFAULT 1
    )""")
    store.run("""CREATE TABLE case_versions (
        version_id TEXT PRIMARY KEY, alert_id TEXT NOT NULL REFERENCES alerts(alert_id),
        run_key TEXT NOT NULL, body TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE(alert_id,run_key)
    )""")
    store.run("""INSERT INTO case_versions(version_id,alert_id,run_key,body)
        SELECT 'legacy_'||md5(alert_id||body),alert_id,'legacy_'||md5(body),body FROM cases""")
    store.run("""CREATE TABLE case_reviews (
        review_id TEXT PRIMARY KEY, sequence BIGSERIAL UNIQUE, alert_id TEXT NOT NULL REFERENCES alerts(alert_id),
        version_id TEXT NOT NULL REFERENCES case_versions(version_id),
        reviewer_id TEXT NOT NULL REFERENCES staff_users(user_id), revision INT NOT NULL,
        outcome TEXT NOT NULL CHECK(outcome IN ('confirmed','rejected','needs_information')),
        reason TEXT NOT NULL, evidence_refs TEXT NOT NULL, share_with_agent BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE(alert_id,revision)
    )""")
    store.run("CREATE INDEX case_review_scope ON case_reviews(alert_id,sequence DESC)")
    store.run("CREATE INDEX case_version_scope ON case_versions(alert_id,created_at DESC)")
