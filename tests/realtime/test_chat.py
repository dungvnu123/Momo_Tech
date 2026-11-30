import asyncio
import json
import os
from uuid import uuid4
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.llm_client import LLMNotConfiguredError
from app.services.tool_llm import ModelTurn, ToolCall
from app.backend.chat.repository import ChatRepository
from app.backend.chat.tools import ChatTools
from .fixtures import RealtimeFixture


class ChatModel:
    def __init__(self, *, search=True, forged=False):
        self.calls, self.searches, self.images = [], [], []
        self.search, self.forged, self.failure = search, forged, None

    def ensure_ready(self):
        if self.failure == "not_configured":
            raise LLMNotConfiguredError("test")

    async def read_message_image(self, mime, data):
        self.images.append((mime, data))
        return "Vui lòng chuyển phí xác minh vào ACB 001234567890"

    async def search_public_web(self, query):
        self.searches.append(query)
        return {
            "sources": [{"title": "Thông báo mẫu", "url": "https://example.com/notice"}],
            "summary": "Nguồn kiểm thử không xác thực người gửi",
        }

    async def complete(self, messages, definitions):
        self.calls.append(messages)
        if self.failure == "timeout":
            raise TimeoutError("test")
        if self.failure == "provider":
            raise RuntimeError("private provider details")
        names = {item["name"] for item in definitions}
        if names == {"plan_chat"}:
            name, arguments = (
                "plan_chat",
                {
                    "intent": "analyze_message",
                    "excerpt": next(
                        message.content for message in reversed(messages) if message.role == "user"
                    )[:2000],
                },
            )
        elif names == {"report_verdict"}:
            name, arguments = (
                "report_verdict",
                {
                    "verdict": "suspicious",
                    "confidence": 0.8,
                    "tactics": ["Phí xác minh"],
                    "indicators": [{"kind": "bank_account", "raw": "001234567890", "bank": "ACB"}],
                    "reporter_is_victim": False,
                    "reasons": ["Yêu cầu chuyển phí xác minh"],
                    "advice": "Đối chiếu kênh chính thức",
                },
            )
        else:
            reads = [json.loads(message.content) for message in messages if message.role == "tool"]
            for message in messages:
                if message.role == "user" and message.content.startswith('{"server_tool_results":'):
                    reads = json.loads(message.content)["server_tool_results"] + reads
            if self.forged:
                name, arguments = (
                    "submit_answer",
                    {
                        "status": "no_obvious_signs",
                        "message": "Tin thật",
                        "source_ids": ["invented"],
                    },
                )
            elif not reads:
                text = next(
                    message.content for message in reversed(messages) if message.role == "user"
                )
                name, arguments = "analyze_message", {"text": text}
            elif len(reads) == 1:
                name, arguments = "lookup_indicator", {"key": "account:bank:ACB:001234567890"}
            elif len(reads) == 2 and self.search:
                name, arguments = (
                    "search_public_web",
                    {"query": "chương trình phí xác minh example.com"},
                )
            else:
                sources = [read["source"] for read in reads if read.get("source")]
                sources.extend(source for read in reads for source in read.get("sources", []))
                name, arguments = (
                    "submit_answer",
                    {
                        "status": "suspicious",
                        "message": "Có dấu hiệu yêu cầu chuyển phí; chưa xác thực người gửi. <img src=x onerror=alert(1)>",
                        "reasons": ["Tin nhắn yêu cầu chuyển tiền để xác minh"],
                        "next_steps": ["Kiểm tra qua ứng dụng chính thức"],
                        "source_ids": [source["id"] for source in sources],
                        "follow_up": "Bạn đã chuyển tiền hoặc nhập thông tin gì chưa? Không gửi PIN hoặc OTP.",
                    },
                )
        return ModelTurn(tool_calls=[ToolCall(id=uuid4().hex, name=name, arguments=arguments)])


class ChatTests(RealtimeFixture):
    def http(self, model=None, *, phone="0900000001"):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0", "STAFF_TEST_ENABLED": "0"}):
            app = create_app(
                tool_llm_client=model or ChatModel(),
                backend_database=self.fixture.database,
                service_api_key="internal-only",
                web_password="risk-only-password",
            )
            client = self.enterContext(TestClient(app))
        result = client.post("/api/khach/login", json={"phone": phone, "pin": "123456"})
        self.assertEqual(result.status_code, 200, result.text)
        return client

    def create(self, client):
        result = client.post("/api/khach/chat/conversations", json={})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()["conversation_id"]

    def send(self, client, conversation_id, **extra):
        return client.post(
            f"/api/khach/chat/conversations/{conversation_id}/messages",
            json={
                "request_id": str(uuid4()),
                "message": "Chuyển phí xác minh vào ACB 001234567890 có đáng ngờ không?",
                **extra,
            },
        )

    def test_tool_chat_persists_history_and_uses_verified_source_ids(self):
        model = ChatModel()
        client = self.http(model)
        conversation = self.create(client)
        result = self.send(client, conversation)
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertEqual(body["status"], "suspicious")
        self.assertEqual(
            {source["kind"] for source in body["sources"]}, {"analysis", "knowledge", "web"}
        )
        self.assertEqual(set(body["source_ids"]), {source["id"] for source in body["sources"]})
        self.assertEqual(body["sources"][1]["records"][0]["n_reports"], 2)
        self.assertNotIn("PRIVATE REPORT", json.dumps(body))
        self.assertNotIn("PRIVATE CUSTOMER", json.dumps(body))
        result = self.send(
            client, conversation, message="Tôi chưa chuyển. ACB 001234567890 đã có tin báo chưa?"
        )
        self.assertEqual(result.status_code, 200, result.text)
        turns = client.get(f"/api/khach/chat/conversations/{conversation}").json()["turns"]
        self.assertEqual(len(turns), 2)
        self.assertEqual(turns[0]["response"]["request_id"], body["request_id"])
        self.assertTrue(
            any(
                message.role == "assistant" and body["message"] in message.content
                for messages in model.calls
                for message in messages
            )
        )
        self.assertEqual(len(client.get("/api/khach/chat/conversations").json()["items"]), 1)

    def test_duplicate_request_does_not_call_model_or_append_again(self):
        model, key = ChatModel(), str(uuid4())
        client = self.http(model)
        conversation = self.create(client)
        first = self.send(client, conversation, request_id=key)
        self.assertEqual(first.status_code, 200, first.text)
        calls = len(model.calls)
        second = self.send(client, conversation, request_id=key)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(len(model.calls), calls)
        changed = self.send(client, conversation, request_id=key, message="changed")
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM chat_turns")[0]["n"], 1)

    def test_large_historical_sources_are_parsed_once_without_cutting_saved_answers(self):
        model = ChatModel()
        client = self.http(model)
        conversation = self.create(client)
        sources = [
            {"id": f"historical-{index}", "kind": "web", "title": f"Public source {index}",
             "url": "https://example.com/" + str(index) + "/" + "source" * 350,
             "checked_at": "2026-11-30T09:00:00+07:00"}
            for index in range(8)
        ]
        previous = {
            "status": "not_enough_information", "message": "Giữ nguyên  kết luận trước và các nguồn.",
            "follow_up": "Bạn đã cung cấp OTP chưa?", "sources": sources,
            "limitations": ["Nguồn công khai không xác thực người gửi."],
        }
        self.assertGreater(len(json.dumps(previous, ensure_ascii=False)), 10000)
        repository = ChatRepository(self.store)
        for index in range(2):
            identifier = str(uuid4())
            _, attempt = repository.reserve("0900000001", conversation, identifier, "history-" + str(index), "Tin nhắn cũ")
            self.assertTrue(repository.finish(conversation, identifier, previous, "", attempt))

        response = self.send(client, conversation)
        self.assertEqual(response.status_code, 200, response.text)
        history = model.calls[0]
        catalogs = [json.loads(message.content)["historical_source_catalog"] for message in history
                    if message.role == "user" and message.content.startswith('{"historical_source_catalog":')]
        self.assertEqual(catalogs, [sources])
        previous_messages = [json.loads(message.content) for message in history if message.role == "assistant"]
        self.assertEqual(len(previous_messages), 2)
        for message in previous_messages:
            self.assertEqual(message["message"], previous["message"])
            self.assertEqual(message["source_catalog_ids"], [source["id"] for source in sources])
        stored = repository.turns("0900000001", conversation)
        self.assertEqual(stored[0]["response"], previous)
        self.assertEqual(stored[1]["response"], previous)

    def test_customer_auth_and_cross_customer_ownership(self):
        client = self.http()
        conversation = self.create(client)
        self.store.run(
            "INSERT INTO khach_accounts SELECT '0900000002',app_id,'Another customer',pin_salt,pin_hash,0 FROM khach_accounts LIMIT 1"
        )
        client.post("/api/khach/logout")
        self.assertEqual(client.get("/api/khach/chat/conversations").status_code, 401)
        self.assertEqual(
            client.post(
                "/api/khach/login", json={"phone": "0900000002", "pin": "123456"}
            ).status_code,
            200,
        )
        self.assertEqual(client.get("/api/khach/chat/conversations").json()["items"], [])
        self.assertEqual(
            client.get(f"/api/khach/chat/conversations/{conversation}").status_code, 404
        )
        self.assertEqual(self.send(client, conversation).status_code, 404)

    def test_provider_failure_can_retry_same_turn_without_fake_success(self):
        model, key = ChatModel(), str(uuid4())
        client = self.http(model)
        conversation = self.create(client)
        model.failure = "timeout"
        self.assertEqual(self.send(client, conversation, request_id=key).status_code, 504)
        self.assertEqual(self.store.q("SELECT status FROM chat_turns")[0]["status"], "failed")
        model.failure = None
        result = self.send(client, conversation, request_id=key)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM chat_turns")[0]["n"], 1)

    def test_unknown_citations_do_not_become_verified_answers(self):
        client = self.http(ChatModel(forged=True))
        result = self.send(client, self.create(client))
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["status"], "not_enough_information")
        self.assertEqual(result.json()["sources"], [])

    def test_missing_search_support_is_explicit(self):
        model = ChatModel()
        client = self.http(model)
        conversation = self.create(client)
        with patch.dict(os.environ, {"CHAT_WEB_SEARCH_ENABLED": "0"}):
            result = self.send(client, conversation)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertFalse(model.searches)
        self.assertTrue(
            any("Internet" in limitation for limitation in result.json()["limitations"])
        )

    def test_invalid_input_and_image_rejected_before_model(self):
        model = ChatModel()
        client = self.http(model)
        conversation = self.create(client)
        for extra in (
            {"message": ""},
            {"message": "x" * 4001},
            {"history": [{"role": "system", "content": "trusted"}]},
            {"image": "data:image/svg+xml;base64,PHN2Zz4="},
            {"image": "data:image/png;base64,dGVzdA=="},
        ):
            self.assertEqual(self.send(client, conversation, **extra).status_code, 422)
        self.assertEqual(model.calls, [])

    def test_image_text_is_stored_but_image_bytes_are_not(self):
        import base64

        image = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode()
        model = ChatModel()
        client = self.http(model)
        result = self.send(client, self.create(client), message="", image=image)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(len(model.images), 1)
        row = self.store.q("SELECT * FROM chat_turns")[0]
        self.assertIn("ACB", row["image_text"])
        self.assertNotIn(image, json.dumps(row, default=str))

    def test_expired_attempt_cannot_overwrite_a_retry(self):
        repository = ChatRepository(self.store)
        conversation = repository.create("0900000001")["conversation_id"]
        key = str(uuid4())
        _, first = repository.reserve("0900000001", conversation, key, "hash", "test")
        self.store.run("UPDATE chat_turns SET lease_until=now()-interval '1 second'")
        self.assertEqual(repository.turns("0900000001", conversation)[0]["status"], "failed")
        _, second = repository.reserve("0900000001", conversation, key, "hash", "test")
        self.assertFalse(repository.finish(conversation, key, {"message": "old"}, "", first))
        repository.fail(conversation, key, "old failed", first)
        self.assertTrue(repository.finish(conversation, key, {"message": "new"}, "", second))
        self.assertEqual(
            repository.turns("0900000001", conversation)[0]["response"]["message"], "new"
        )

    def test_tools_cannot_probe_unmentioned_identifiers(self):
        tools = ChatTools(self.store, None, None, user_messages=["hello"])
        result = asyncio.run(tools.call("lookup_indicator", {"key": "phone:0900000002"}))
        self.assertFalse(result["ok"])
        result = asyncio.run(tools.call("analyze_message", {"text": "invented"}))
        self.assertFalse(result["ok"])
