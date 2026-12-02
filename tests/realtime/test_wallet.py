import asyncio
import json
import os
from unittest.mock import patch, AsyncMock, Mock
from fastapi.testclient import TestClient
from app.ai.shield.schemas import ReportAnalysis
from app.backend.knowledge.reports import report_view
from app.backend.http.common import report_history_count, times_reported
from app.backend.events import wallet as event_writes
from app.backend.wallet import persistence
from app.main import create_app
from .fixtures import RealtimeFixture


class WalletTests(RealtimeFixture):
    def test_inconclusive_report_is_saved_and_replayed_without_emitting_a_fraud_alert(self):
        acc = {"phone": "0900000001", "app_id": "A"}
        ts = "2026-11-01T09:00:00"
        account = "000000000986"
        text = f"Đối chiếu STK {account} ACB với biên nhận ghi tài khoản 000000000987."
        lead = {"kind": "bank_account", "raw": "000000000987", "number": "000000000987"}
        result = {"verdict": "inconclusive", "assessment_status": "inconclusive", "mode": "rules_fallback",
                  "reasons": ["Chưa đủ thông tin."], "reporter_is_victim": False,
                  "indicators": {"accounts": [account], "phones": [], "urls": []}, "unresolved_receivers": [lead],
                  "canonical_indicators": [f"account:bank:ACB:{account}"]}
        notify = Mock()
        for write in (persistence.report, event_writes.report):
            with self.subTest(writer=write.__module__):
                msg_id = self.store.q(
                    "INSERT INTO khach_inbox(phone,ts,body,kind) VALUES (?,?,?,'unknown') RETURNING msg_id",
                    acc["phone"], ts, text,
                )[0]["msg_id"]
                self.assertEqual(write(self.store, acc, msg_id, text, result, ts, notify), result)
                replayed = write(self.store, acc, msg_id, text, {"verdict": "scam"}, ts, notify)
                self.assertEqual(replayed, result)
                record = self.store.q("SELECT report_id,reported_verdict FROM khach_inbox WHERE msg_id=?", msg_id)[0]
                self.assertEqual(record["reported_verdict"], "inconclusive")
                events = self.store.q("SELECT payload FROM ai_events WHERE source_id=?", record["report_id"])
                self.assertEqual(len(events), 1)
                self.assertIsNone(json.loads(events[0]["payload"])["alert_id"])
        notify.assert_not_called()
        self.assertEqual(report_history_count(self.store, result), 0)
        self.assertEqual(times_reported(self.store, [account]), 0)
        self.assertEqual(self.store.reports_mentioning(result["canonical_indicators"])["n"], 2)

        model_result = ReportAnalysis(
            verdict="safe", confidence=.8, reporter_is_victim=False, unresolved_receivers=[lead],
            reasons=["Biên nhận chưa có yêu cầu thanh toán."], advice="Đối chiếu thông tin trong ứng dụng.",
        )
        with patch.object(self.service.service, "analyze_report", new=AsyncMock(return_value=model_result)) as analyze:
            for _ in range(2):
                self.assertTrue(asyncio.run(self.service.process_one()))
            self.assertEqual(analyze.await_count, 2)
        for row in self.store.q("SELECT i.reported_verdict,r.analysis FROM khach_inbox i JOIN reports r USING(report_id)"):
            self.assertEqual(row["reported_verdict"], "safe")
            self.assertEqual(json.loads(row["analysis"])["verdict"], row["reported_verdict"])

    def test_demo_accounts_only_when_demo_mode(self):
        """Bản dự thi: DEMO_AUTOFILL=1 → ghi chú tài khoản khách dùng thử; không bật → 404, không lộ tên/SĐT/PIN."""
        for demo in (False, True):
            with (
                patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0", "DEMO_AUTOFILL": "1" if demo else "", "DEMO_PIN": "123456"}),
                patch("app.security.DEMO_AUTOFILL", demo),
            ):
                application = create_app(tool_llm_client=self.client, backend_database=self.fixture.database,
                                         graph_database=self.graph, service_api_key="", web_password="")
                with TestClient(application) as client:
                    response = client.get("/api/khach/demo")
                    if demo:
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual({(a["phone"], a["pin"]) for a in response.json()}, {("0900000001", "123456")})
                    else:
                        self.assertEqual(response.status_code, 404)
                        self.assertNotIn("0900000001", response.text)
                    self.assertEqual(client.post("/api/khach/login", json={"phone": "0900000001", "pin": "123456"}).status_code, 200)

    def test_reporting_same_inbox_message_twice_creates_one_event(self):
        text = "Please send money to ACB 001234567890"
        msg = self.store.q(
            "INSERT INTO khach_inbox(phone,ts,body,kind) VALUES ('0900000001','2026-11-01T09:00:00',?,'unknown') RETURNING msg_id",
            text,
        )[0]["msg_id"]
        result = report_view(
            ReportAnalysis(
                verdict="scam",
                confidence=0.8,
                reporter_is_victim=False,
                indicators=[{"kind": "bank_account", "raw": "001234567890", "bank": "ACB"}],
                reasons=["Test source"],
                advice="Verify",
            )
        )
        with (
            patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0"}),
            patch("app.backend.wallet.inbox.ai_report", new=AsyncMock(return_value=result)),
        ):
            application = create_app(
                tool_llm_client=self.client,
                backend_database=self.fixture.database,
                graph_database=self.graph,
                service_api_key="",
                web_password="",
            )
            with TestClient(application) as client:
                client.post("/api/khach/login", json={"phone": "0900000001", "pin": "123456"})
                for _ in range(2):
                    response = client.post(f"/api/khach/report/{msg}")
                    self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM ai_events")[0]["n"], 1)
        self.assertEqual(
            self.store.q("SELECT COUNT(*) AS n FROM reports WHERE report_id LIKE 'TBL%'")[0]["n"], 1
        )

    def test_customer_api_loan_transfer_and_worker_end_to_end(self):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0"}):
            application = create_app(
                tool_llm_client=self.client,
                backend_database=self.fixture.database,
                graph_database=self.graph,
                service_api_key="",
                web_password="",
            )
            with TestClient(application) as client:
                self.assertEqual(
                    client.post(
                        "/api/khach/login", json={"phone": "0900000001", "pin": "123456"}
                    ).status_code,
                    200,
                )
                loan = client.post("/api/khach/loan", json={"amount": 2000000})
                self.assertEqual(loan.status_code, 200, loan.text)
                response = client.post(
                    "/api/khach/transfer",
                    json={
                        "to_type": "bank",
                        "to_id": "012345678912",
                        "to_bank": "ACB",
                        "to_name": "Someone else",
                        "amount": 500000,
                        "note": "",
                        "coached": True,
                    },
                )
                self.assertEqual(response.status_code, 200, response.text)
                warned = response.json()   # trợ lý: rủi ro cao → chỉ khuyến nghị, CHƯA chuyển, khách tự quyết
                self.assertEqual((warned["decision"], warned.get("needs_confirm"), warned.get("status")), ("hold", True, None))
                response = client.post("/api/khach/transfer", json={
                    "to_type": "bank", "to_id": "012345678912", "to_bank": "ACB", "to_name": "Someone else",
                    "amount": 500000, "note": "", "coached": True, "confirm": True, "intent_id": warned["intent_id"]})
                self.assertEqual((response.json()["status"], response.json()["flagged"]), ("done", True))
                application.state.realtime_service.client = self.client
                for _ in range(2):
                    client.post("/api/ai/realtime/process")
                events = client.get("/api/ai/realtime/events").json()
                transfer_event = next((e for e in events if e["kind"] == "transfer"))
                self.assertEqual(transfer_event["status"], "completed", transfer_event)
                result = json.loads(transfer_event["result"])
                case = json.loads(
                    self.store.q("SELECT body FROM cases WHERE alert_id=?", result["alert_id"])[0][
                        "body"
                    ]
                )
                self.assertEqual(
                    case["transaction_assessments"][0]["transfer_id"],
                    response.json()["transfer_id"],
                )


class IdempotencyTests(RealtimeFixture):
    """Gửi lặp vay/chuyển tiền (double click, mạng chập rồi gửi lại, 2 request đồng thời) chỉ ghi 1 nghiệp vụ."""

    def http(self):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0"}):
            application = create_app(tool_llm_client=self.client, backend_database=self.fixture.database,
                                     graph_database=self.graph, service_api_key="", web_password="")
        client = self.enterContext(TestClient(application))
        client.post("/api/khach/login", json={"phone": "0900000001", "pin": "123456"})
        return client

    def count(self, table):
        return self.store.q(f"SELECT COUNT(*) AS n FROM {table}")[0]["n"]

    def balance(self):
        return self.store.q("SELECT balance FROM khach_accounts WHERE phone='0900000001'")[0]["balance"]

    def test_loan_retry_with_same_key_writes_once(self):
        client, before = self.http(), self.count("khach_loans")
        first = client.post("/api/khach/loan", json={"amount": 2000000}, headers={"Idempotency-Key": "loan-1"})
        again = client.post("/api/khach/loan", json={"amount": 2000000}, headers={"Idempotency-Key": "loan-1"})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(again.json()["loan_id"], first.json()["loan_id"])
        self.assertTrue(again.json()["replayed"])
        self.assertEqual(self.count("khach_loans"), before + 1)
        other = client.post("/api/khach/loan", json={"amount": 3000000}, headers={"Idempotency-Key": "loan-1"})
        self.assertEqual(other.status_code, 409)
        self.assertEqual(self.count("khach_loans"), before + 1)

    def test_transfer_retry_returns_stored_result_without_second_debit(self):
        client = self.http()
        client.post("/api/khach/loan", json={"amount": 2000000})
        body = {"to_type": "bank", "to_id": "012345678912", "to_bank": "ACB", "to_name": "Someone else",
                "amount": 500000, "note": "", "coached": True}
        intent = client.post("/api/khach/transfer", json=body).json()["intent_id"]   # cảnh báo trước, khách xác nhận sau
        body = {**body, "confirm": True, "intent_id": intent}
        before = self.count("khach_transfers"), self.count("ai_events")
        first = client.post("/api/khach/transfer", json=body, headers={"Idempotency-Key": "tx-1"})
        again = client.post("/api/khach/transfer", json=body, headers={"Idempotency-Key": "tx-1"})
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(again.json()["transfer_id"], first.json()["transfer_id"])
        self.assertEqual((self.count("khach_transfers"), self.count("ai_events")), (before[0] + 1, before[1] + 1))
        changed = client.post("/api/khach/transfer", json={**body, "amount": 600000}, headers={"Idempotency-Key": "tx-1"})
        self.assertEqual(changed.status_code, 409)

    def test_concurrent_done_transfers_with_same_key_debit_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from app.backend.wallet import persistence as writes
        from app.backend.wallet.schemas import TransferIn
        from app.backend.store import Tools
        self.store.run("UPDATE khach_accounts SET balance=1000000 WHERE phone='0900000001'")
        acc = {"phone": "0900000001", "app_id": "A"}
        body = TransferIn(to_type="bank", to_id="012345678912", to_bank="ACB", to_name="Me", amount=400000)
        ctx = {"to_id": "012345678912"}
        decision = {"decision": "allow", "reasons": []}

        def send(_):
            store = Tools(self.fixture.database)   # mỗi luồng 1 kết nối, như 2 request HTTP thật
            try:
                return writes.transfer(store, acc, body, ctx, decision, "app", "2026-11-01T09:05:00",
                                       lambda _: None, key="same")["transfer_id"]
            finally:
                store.db.close()

        with ThreadPoolExecutor(2) as pool:
            ids = list(pool.map(send, range(2)))
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(self.balance(), 600000)


class RecipientScopeTests(RealtimeFixture):
    """Cùng dãy số ở 2 ngân hàng là 2 người nhận khác nhau: không gộp SIMO, đường dây, lịch sử quen, danh bạ."""

    http = IdempotencyTests.http

    def test_same_number_other_bank_is_not_the_flagged_recipient(self):
        number = "012345678912"
        self.store.run("INSERT INTO simo_list VALUES ('bank','ACB',?)", number)
        self.store.run("INSERT INTO ring_accounts VALUES ('bank','ACB',?,'C1','fraud_ring',3)", number)
        self.store.run("INSERT INTO khach_transfers(phone,ts,to_type,to_id,to_bank,to_name,amount,note,decision,reasons,status) "
                       "VALUES ('0900000001','2026-11-01T08:00:00','bank',?,'ACB','X',100000,'','allow','[]','done')", number)
        client = self.http()
        acb = client.get(f"/api/khach/lookup?to_id={number}&to_type=bank&to_bank=acb").json()
        vcb = client.get(f"/api/khach/lookup?to_id={number}&to_type=bank&to_bank=VCB").json()
        self.assertEqual(len([x for x in acb["labels"] if "SIMO" in x or "đường dây" in x]), 2)
        self.assertFalse(any("SIMO" in x or "đường dây" in x for x in vcb["labels"]))
        from app.backend.wallet.schemas import TransferIn
        from app.backend.wallet.transfers import build_ctx
        wallet = client.app.state.wallet
        acc = {"phone": "0900000001", "app_id": "A", "display_name": "A", "balance": 10_000_000}
        ctx = {bank: build_ctx(wallet, acc, TransferIn(to_type="bank", to_id=number, to_bank=bank, to_name="X Y", amount=100000))
               for bank in ("ACB", "VCB")}
        self.assertTrue(ctx["ACB"]["simo_flag"] and ctx["ACB"]["ring_case"] and ctx["ACB"]["prior_transfers_to_recipient"] == 1)
        self.assertFalse(ctx["VCB"]["simo_flag"] or ctx["VCB"]["ring_case"] or ctx["VCB"]["prior_transfers_to_recipient"])


class TransferIntentTests(RealtimeFixture):
    """Cảnh báo → xác nhận: chỉ thực thi đúng nội dung đã chấm, đúng 1 lần."""

    http = IdempotencyTests.http
    WARN = {"decision": "warn", "reasons": ["Chuyển gần hết khoản vay cho người lạ"], "message_for_customer": "Kiểm tra lại",
            "mode": "luật (test)"}
    BODY = {"to_type": "bank", "to_id": "012345678912", "to_bank": "ACB", "to_name": "Someone else", "amount": 500000, "note": ""}

    def test_confirm_executes_once_and_only_for_the_warned_content(self):
        with patch("app.backend.wallet.transfers.ai_transfer", new=AsyncMock(return_value=self.WARN)):
            client = self.http()
            client.post("/api/khach/loan", json={"amount": 2000000})
            warn = client.post("/api/khach/transfer", json=self.BODY).json()
            self.assertTrue(warn["needs_confirm"])
            intent = warn["intent_id"]
            before = self.store.q("SELECT COUNT(*) AS n FROM khach_transfers")[0]["n"]
            confirm = {**self.BODY, "confirm": True, "intent_id": intent}
            self.assertEqual(client.post("/api/khach/transfer", json={**confirm, "confirm": True, "intent_id": None}).status_code, 409)
            self.assertEqual(client.post("/api/khach/transfer", json={**confirm, "amount": 600000}).status_code, 409)
            done = client.post("/api/khach/transfer", json=confirm, headers={"Idempotency-Key": "c1"})
            self.assertEqual(done.status_code, 200, done.text)
            again = client.post("/api/khach/transfer", json=confirm, headers={"Idempotency-Key": "c2"})   # key khác, cùng intent
            self.assertEqual(again.status_code, 409)
            self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM khach_transfers")[0]["n"], before + 1)

    def test_migrations_are_versioned_and_safe_to_rerun(self):
        from app.backend.events import ensure_schema
        from app.backend.events.schema import MIGRATIONS
        self.store.run("INSERT INTO idempotency_requests (phone,operation,key,request_hash) VALUES ('0900000001','loan','k','h')")
        for _ in range(2):
            self.assertTrue(ensure_schema(self.store))
        versions = [r["version"] for r in self.store.q("SELECT version FROM schema_migrations ORDER BY version")]
        self.assertEqual(versions, [v for v, _ in MIGRATIONS])
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM idempotency_requests")[0]["n"], 1)
