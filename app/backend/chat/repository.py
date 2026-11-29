import json
from uuid import uuid4

from fastapi import HTTPException


class ChatRepository:
    def __init__(self, store):
        self.store = store

    def owned(self, phone, conversation_id, *, lock=False):
        rows = self.store.q(
            "SELECT conversation_id, title FROM chat_conversations WHERE phone=? AND conversation_id=?"
            + (" FOR UPDATE" if lock else ""),
            phone,
            conversation_id,
        )
        if not rows:
            raise HTTPException(404, "Không tìm thấy cuộc trò chuyện")
        return rows[0]

    def create(self, phone):
        identifier = uuid4().hex
        self.store.run(
            "INSERT INTO chat_conversations(conversation_id,phone) VALUES (?,?)", identifier, phone
        )
        return {"conversation_id": identifier, "title": "Cuộc trò chuyện mới"}

    def list(self, phone):
        return self.store.q(
            "SELECT conversation_id,title,updated_at::text FROM chat_conversations WHERE phone=? "
            "ORDER BY updated_at DESC, conversation_id LIMIT 20",
            phone,
        )

    def turns(self, phone, conversation_id):
        self.owned(phone, conversation_id)
        self.store.run(
            "UPDATE chat_turns SET status='failed',error_code='expired' WHERE conversation_id=? "
            "AND status='running' AND lease_until < now()",
            conversation_id,
        )
        rows = self.store.q(
            "SELECT turn_id,request_id,message,image_text,status,response,error_code,created_at::text "
            "FROM chat_turns WHERE conversation_id=? ORDER BY turn_id DESC LIMIT 20",
            conversation_id,
        )
        return [
            {**row, "response": json.loads(row["response"]) if row["response"] else None}
            for row in reversed(rows)
        ]

    def reserve(self, phone, conversation_id, request_id, digest, message):
        with self.store.transaction():
            self.owned(phone, conversation_id, lock=True)
            self.store.run(
                "UPDATE chat_turns SET status='failed',error_code='expired' WHERE conversation_id=? "
                "AND status='running' AND lease_until < now()",
                conversation_id,
            )
            old = self.store.q(
                "SELECT * FROM chat_turns WHERE conversation_id=? AND request_id=?",
                conversation_id,
                request_id,
            )
            if old and old[0]["request_hash"] != digest:
                raise HTTPException(409, "Mã gửi đã được dùng cho nội dung khác")
            if old and old[0]["status"] == "completed":
                return json.loads(old[0]["response"]), None
            if self.store.q(
                "SELECT 1 FROM chat_turns WHERE conversation_id=? AND status='running'",
                conversation_id,
            ):
                raise HTTPException(
                    409, "Cuộc trò chuyện đang được xử lý; vui lòng chờ rồi tải lại"
                )
            attempt = uuid4().hex
            if old:
                self.store.run(
                    "UPDATE chat_turns SET status='running',error_code=NULL,attempt_id=?,lease_until=now()+interval '150 seconds' "
                    "WHERE conversation_id=? AND request_id=?",
                    attempt,
                    conversation_id,
                    request_id,
                )
            else:
                count = self.store.q(
                    "SELECT COUNT(*) AS n FROM chat_turns WHERE conversation_id=?", conversation_id
                )[0]["n"]
                if count >= 100:
                    raise HTTPException(
                        422, "Cuộc trò chuyện đã dài; hãy bắt đầu cuộc trò chuyện mới"
                    )
                self.store.run(
                    "INSERT INTO chat_turns(conversation_id,request_id,request_hash,message,status,lease_until,attempt_id) "
                    "VALUES (?,?,?,?,'running',now()+interval '150 seconds',?)",
                    conversation_id,
                    request_id,
                    digest,
                    message,
                    attempt,
                )
            self.store.run(
                "UPDATE chat_conversations SET title=CASE WHEN title='Cuộc trò chuyện mới' THEN ? ELSE title END, "
                "updated_at=now() WHERE conversation_id=?",
                message[:60],
                conversation_id,
            )
        return None, attempt

    def finish(self, conversation_id, request_id, response, image_text, attempt):
        with self.store.transaction():
            changed = self.store.run(
                "UPDATE chat_turns SET status='completed',response=?,image_text=?,finished_at=now() "
                "WHERE conversation_id=? AND request_id=? AND status='running' AND attempt_id=?",
                json.dumps(response, ensure_ascii=False),
                image_text,
                conversation_id,
                request_id,
                attempt,
            ).rowcount
            if changed:
                self.store.run(
                    "UPDATE chat_conversations SET updated_at=now() WHERE conversation_id=?",
                    conversation_id,
                )
            return bool(changed)

    def fail(self, conversation_id, request_id, code, attempt):
        self.store.run(
            "UPDATE chat_turns SET status='failed',error_code=? WHERE conversation_id=? AND request_id=? "
            "AND status='running' AND attempt_id=?",
            code,
            conversation_id,
            request_id,
            attempt,
        )
