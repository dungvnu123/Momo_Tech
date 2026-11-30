import asyncio
import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx

from app.ai.realtime.service import RealtimeService
from app.backend.cases.runs import _execute
from app.middleware.request_context import RequestContextMiddleware
from app.services.deepseek_client import DeepSeekAPIError, DeepSeekToolClient
from app.services.llm_usage import TRACE_FIELDS, async_llm_trace, capture_usage, llm_feature, llm_trace, record_usage
from app.services.tool_llm import ToolMessage


def completion():
    return {"id": "response-test", "choices": [{"finish_reason": "stop", "message": {
        "role": "assistant", "content": "Answer unchanged",
    }}], "usage": {"prompt_tokens": 20, "completion_tokens": 5, "total_tokens": 25}}


class AITracingTests(unittest.IsolatedAsyncioTestCase):
    def record(self, **options):
        return record_usage({"model": "test-model"}, None, status_code=200, attempt=1,
                            duration_ms=1, **options)

    def ids(self, record):
        return {key: record[key] for key in TRACE_FIELDS if key in record}

    def transport(self, handler):
        original = httpx.AsyncClient
        transport = httpx.MockTransport(handler)

        def client(*args, **kwargs):
            return original(*args, **kwargs, transport=transport)

        return patch("app.services.deepseek_client.httpx.AsyncClient", side_effect=client)

    def scope(self, request_id="request-test"):
        return {"type": "http", "method": "POST", "path": "/test", "headers": [
            (b"x-request-id", request_id.encode()), (b"authorization", b"PRIVATE_HEADER"),
        ], "query_string": b"secret=PRIVATE_QUERY", "route": SimpleNamespace(path="/test")}

    async def test_metadata_sinks_are_app_local_and_never_change_model_payloads(self):
        first, second = [], []

        async def downstream(scope, receive, send):
            self.record()
            await asyncio.sleep(0)
            self.record()

        middleware = RequestContextMiddleware(downstream)
        a, b = self.scope("first-app"), self.scope("second-app")
        a["app"] = SimpleNamespace(state=SimpleNamespace(ai_usage_store=SimpleNamespace(record=first.append)))
        b["app"] = SimpleNamespace(state=SimpleNamespace(ai_usage_store=SimpleNamespace(record=second.append)))
        with self.assertLogs("app.llm.usage", level="INFO"):
            await asyncio.gather(middleware(a, None, None), middleware(b, None, None))
            self.record()
        self.assertEqual(len(first), 2)
        self.assertEqual(len(second), 2)
        self.assertEqual({row["request_id"] for row in first}, {"first-app"})
        self.assertEqual({row["request_id"] for row in second}, {"second-app"})

    async def test_broken_storage_is_best_effort_and_restores_parent_capture(self):
        captured, observed = [], []

        def broken_sink(record):
            record.clear()
            raise OSError("PRIVATE_STORAGE_FAILURE")

        with self.assertLogs("app.llm.usage", level="INFO") as logs:
            with capture_usage(captured.append):
                with capture_usage(broken_sink):
                    result = self.record(observer=observed.append)
                self.record()
            self.record()
        self.assertEqual(len(captured), 1)
        self.assertEqual(observed, [result])
        self.assertEqual(result["model"], "test-model")
        self.assertNotIn("PRIVATE_STORAGE_FAILURE", "\n".join(logs.output))

    async def test_nested_trace_preserves_parent_and_utc_timestamp(self):
        before = datetime.now(timezone.utc)
        with self.assertLogs("app.llm.usage", level="INFO"):
            with llm_trace(request_id="outer-request", run_id="outer-run"), llm_feature("shield_test"):
                async with async_llm_trace(run_id="inner-run", alert_id="AL1"):
                    inner = self.record()
                outer = self.record()
            empty = self.record()
        self.assertEqual(self.ids(inner), {"request_id": "outer-request", "run_id": "inner-run", "alert_id": "AL1"})
        self.assertEqual(self.ids(outer), {"request_id": "outer-request", "run_id": "outer-run"})
        self.assertEqual(self.ids(empty), {})
        self.assertEqual(inner["feature"], "shield_test")
        self.assertEqual(empty["feature"], "text")
        timestamp = datetime.fromisoformat(inner["timestamp"])
        self.assertEqual(timestamp.utcoffset().total_seconds(), 0)
        self.assertLess(abs((timestamp - before).total_seconds()), 5)

    async def test_concurrent_requests_and_thread_reads_remain_isolated(self):
        ready, release = asyncio.Event(), asyncio.Event()
        started = 0

        async def request(identifier):
            nonlocal started
            async with async_llm_trace(request_id=identifier):
                started += 1
                if started == 2:
                    ready.set()
                await release.wait()
                with llm_trace(run_id="run-" + identifier):
                    record = await asyncio.to_thread(self.record)
                    await asyncio.sleep(0)
                return self.ids(record), self.ids(self.record())

        with self.assertLogs("app.llm.usage", level="INFO"):
            first = asyncio.create_task(request("first"))
            second = asyncio.create_task(request("second"))
            await ready.wait()
            self.assertEqual(self.ids(self.record()), {})
            release.set()
            results = await asyncio.gather(first, second)
        self.assertEqual(results, [
            ({"request_id": "first", "run_id": "run-first"}, {"request_id": "first"}),
            ({"request_id": "second", "run_id": "run-second"}, {"request_id": "second"}),
        ])

    async def test_background_task_inherits_creation_context_without_mutating_parent(self):
        release = asyncio.Event()

        async def background():
            await release.wait()
            with llm_trace(event_id="transfer:KT1"):
                return self.record()

        with self.assertLogs("app.llm.usage", level="INFO"):
            with llm_trace(request_id="origin-request"):
                task = asyncio.create_task(background())
                with llm_trace(request_id="later-request"):
                    self.assertEqual(self.ids(self.record()), {"request_id": "later-request"})
            release.set()
            result = await task
            self.assertEqual(self.ids(self.record()), {})
        self.assertEqual(self.ids(result), {"request_id": "origin-request", "event_id": "transfer:KT1"})

    async def test_exception_and_cancellation_restore_outer_trace(self):
        entered, after_cancel = asyncio.Event(), []

        async def cancellable():
            try:
                async with async_llm_trace(run_id="cancelled-run"):
                    entered.set()
                    await asyncio.Event().wait()
            except asyncio.CancelledError:
                after_cancel.append(self.record())
                raise

        with self.assertLogs("app.llm.usage", level="INFO"):
            with llm_trace(request_id="outer"):
                with self.assertRaisesRegex(RuntimeError, "expected"):
                    async with async_llm_trace(run_id="failed-run"):
                        raise RuntimeError("expected")
                self.assertEqual(self.ids(self.record()), {"request_id": "outer"})
                task = asyncio.create_task(cancellable())
                await entered.wait()
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertEqual(self.ids(after_cancel[0]), {"request_id": "outer"})
            self.assertEqual(self.ids(self.record()), {})

    async def test_trace_ignores_unknown_fields_and_invalid_values_without_logging_content(self):
        with self.assertLogs("app.llm.usage", level="INFO") as logs:
            with llm_trace(request_id="valid-parent"):
                with llm_trace(request_id="PRIVATE\nHEADER", run_id="x" * 129,
                               alert_id=123, event_id={"text": "PRIVATE_OBJECT"},
                               conversation_id="conversation-1", chat_request_id="turn-1",
                               api_key="PRIVATE_API_KEY", phone="0900000099", text="PRIVATE_CONTENT"):
                    record = record_usage({"model": "test-model", "messages": [{"content": "PRIVATE_PROMPT"}]},
                                          {"private": "PRIVATE_RESPONSE"}, status_code=200, attempt=1, duration_ms=1)
        self.assertEqual(self.ids(record), {"request_id": "valid-parent", "conversation_id": "conversation-1", "chat_request_id": "turn-1"})
        self.assertNotIn("PRIVATE", "\n".join(logs.output))
        self.assertNotIn("0900000099", json.dumps(record))

    async def test_http_request_id_reaches_model_usage_without_changing_model_payload(self):
        sent, observations, asgi_messages = [], [], []

        def handler(request):
            sent.append(json.loads(request.content))
            return httpx.Response(200, json=completion())

        client = DeepSeekToolClient(api_key="PRIVATE_KEY", model="deepseek-flash", usage_observer=observations.append)
        messages = [ToolMessage(role="user", content="PRIVATE_CUSTOMER_TEXT")]

        async def downstream(scope, receive, send):
            self.assertEqual((await client.complete(messages, [])).text, "Answer unchanged")
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        async def receive():
            return {"type": "http.request", "body": b""}

        async def send(message):
            asgi_messages.append(message)

        with self.transport(handler), self.assertLogs("app.llm.usage", level="INFO") as logs:
            await client.complete(messages, [])
            await RequestContextMiddleware(downstream)(self.scope("http-trace-1"), receive, send)
            after = self.record()
        self.assertEqual(sent[0], sent[1])
        self.assertEqual(self.ids(observations[0]), {})
        self.assertEqual(self.ids(observations[1]), {"request_id": "http-trace-1"})
        self.assertIn((b"x-request-id", b"http-trace-1"), asgi_messages[0]["headers"])
        self.assertEqual(self.ids(after), {})
        self.assertNotIn("PRIVATE", "\n".join(logs.output))

    async def test_http_error_restores_context_and_preserves_original_exception(self):
        seen = []

        async def downstream(scope, receive, send):
            seen.append(self.record())
            raise RuntimeError("expected-business-error")

        with self.assertLogs("app.llm.usage", level="INFO"):
            with llm_trace(event_id="outer-event"):
                with self.assertRaisesRegex(RuntimeError, "expected-business-error"):
                    await RequestContextMiddleware(downstream)(self.scope("failed-http"), None, None)
                self.assertEqual(self.ids(self.record()), {"event_id": "outer-event"})
        self.assertEqual(self.ids(seen[0]), {"event_id": "outer-event", "request_id": "failed-http"})

    async def test_broken_logger_and_observer_cannot_change_success_or_create_retries(self):
        sent, observations = [], []

        def handler(request):
            sent.append(request)
            return httpx.Response(200, json=completion())

        def broken_observer(record):
            observations.append(record)
            raise RuntimeError("PRIVATE_OBSERVER_DETAIL")

        client = DeepSeekToolClient(api_key="PRIVATE_KEY", model="deepseek-flash", usage_observer=broken_observer)
        with self.transport(handler), patch("app.services.llm_usage.logger.log", side_effect=OSError("PRIVATE_LOG_FAILURE")) as log:
            with llm_trace(run_id="IR-test", alert_id="AL1"):
                result = await client.complete([ToolMessage(role="user", content="PRIVATE_CUSTOMER")], [])
        self.assertEqual(result.text, "Answer unchanged")
        self.assertEqual(len(sent), 1)
        self.assertEqual(len(observations), 1)
        self.assertEqual(self.ids(observations[0]), {"run_id": "IR-test", "alert_id": "AL1"})
        self.assertEqual(log.call_count, 2)
        self.assertNotIn("PRIVATE", str(log.call_args_list))

    async def test_telemetry_failures_preserve_timeout_402_and_cancellation(self):
        for scenario, expected, error_code in (("timeout", TimeoutError, "timeout"),
                                                ("balance", DeepSeekAPIError, "insufficient_balance"),
                                                ("cancelled", asyncio.CancelledError, "cancelled")):
            with self.subTest(scenario=scenario):
                observations, requests = [], []

                def handler(request):
                    requests.append(request)
                    if scenario == "timeout":
                        raise httpx.ReadTimeout("PRIVATE_NETWORK", request=request)
                    if scenario == "cancelled":
                        raise asyncio.CancelledError()
                    return httpx.Response(402, json={"error": {"message": "PRIVATE_PROVIDER"}})

                def broken_observer(record):
                    observations.append(record)
                    raise RuntimeError("PRIVATE_OBSERVER")

                client = DeepSeekToolClient(api_key="PRIVATE_KEY", model="deepseek-flash", usage_observer=broken_observer)
                with self.transport(handler), patch("app.services.llm_usage.logger.log", side_effect=OSError("broken logger")):
                    with llm_trace(request_id="error-request"):
                        with self.assertRaises(expected):
                            await client.complete([ToolMessage(role="user", content="PRIVATE_CUSTOMER")], [])
                    self.assertEqual(self.ids(self.record()), {})
                self.assertEqual(len(requests), 1)
                self.assertEqual(len(observations), 1)
                self.assertEqual(observations[0]["error_code"], error_code)
                self.assertEqual(self.ids(observations[0]), {"request_id": "error-request"})

    async def test_background_investigation_trace_covers_generator_and_restores_caller(self):
        observed = []

        async def investigate(alert):
            observed.append(self.record())
            yield {"type": "step", "result": "read"}
            await asyncio.sleep(0)
            observed.append(self.record())
            yield {"type": "case", "case": {"status": "completed", "mode": "deepseek"}}

        store = SimpleNamespace(run=Mock())
        with self.assertLogs("app.llm.usage", level="INFO"):
            with llm_trace(request_id="originating-http"):
                await _execute(store, SimpleNamespace(investigate=investigate), {"alert_id": "AL1"}, "IR-background")
                self.assertEqual(self.ids(self.record()), {"request_id": "originating-http"})
        self.assertEqual([self.ids(row) for row in observed], [
            {"request_id": "originating-http", "run_id": "IR-background", "alert_id": "AL1"},
            {"request_id": "originating-http", "run_id": "IR-background", "alert_id": "AL1"},
        ])

    async def test_realtime_job_event_trace_is_reset_between_claims(self):
        store = SimpleNamespace(db=SimpleNamespace(close=Mock()))
        service = RealtimeService("unused", "unused", None, None)
        observed = []

        async def process(fake_store, event):
            observed.append(self.record())
            await asyncio.sleep(0)

        service._process = process
        with patch("app.ai.realtime.service.Tools", return_value=store), patch(
            "app.ai.realtime.service.jobs.claim", side_effect=[{"event_id": "loan:KL1"}, {"event_id": "transfer:KT2"}]
        ), self.assertLogs("app.llm.usage", level="INFO"):
            self.assertTrue(await service.process_one())
            self.assertEqual(self.ids(self.record()), {})
            self.assertTrue(await service.process_one())
            self.assertEqual(self.ids(self.record()), {})
        self.assertEqual([self.ids(row) for row in observed], [{"event_id": "loan:KL1"}, {"event_id": "transfer:KT2"}])
        self.assertEqual(store.db.close.call_count, 2)
