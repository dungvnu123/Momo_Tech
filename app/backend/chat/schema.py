def migrate_chat(store):
    store.run("""CREATE TABLE IF NOT EXISTS chat_conversations (
        conversation_id TEXT PRIMARY KEY, phone TEXT NOT NULL REFERENCES khach_accounts(phone) ON DELETE CASCADE,
        title TEXT NOT NULL DEFAULT 'Cuộc trò chuyện mới',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    store.run(
        "CREATE INDEX IF NOT EXISTS chat_conversations_owner ON chat_conversations(phone, updated_at DESC)"
    )
    store.run("""CREATE TABLE IF NOT EXISTS chat_turns (
        turn_id BIGSERIAL PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES chat_conversations ON DELETE CASCADE,
        request_id TEXT NOT NULL, request_hash TEXT NOT NULL, message TEXT NOT NULL, image_text TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL, response TEXT, error_code TEXT, lease_until TIMESTAMPTZ, attempt_id TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), finished_at TIMESTAMPTZ,
        UNIQUE(conversation_id,request_id)
    )""")
    store.run(
        "CREATE UNIQUE INDEX IF NOT EXISTS chat_one_running ON chat_turns(conversation_id) WHERE status='running'"
    )
