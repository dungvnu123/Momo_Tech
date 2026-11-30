import asyncio
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app.services.deepseek_client import DeepSeekToolClient
from app.services.llm_client import LLMNotConfiguredError
from app.services.llm_factory import configured_tool_client
from app.services.tool_llm import ToolMessage, UnconfiguredToolLLMClient


def completion(*, content="Xin chào", tool_calls=None, finish_reason="stop", **message):
    return {
        "choices": [{
            "finish_reason": finish_reason,
            "message": {
                "role": "assistant", "content": content,
                **({"tool_calls": tool_calls} if tool_calls is not None else {}),
                **message,
            },
        }],
    }


class DeepSeekAdapterTests(unittest.IsolatedAsyncioTestCase):
    def transport(self, handler):
        original = httpx.AsyncClient
        transport = httpx.MockTransport(handler)

        def client(*args, **kwargs):
            kwargs["transport"] = transport
            return original(*args, **kwargs)

        return patch("app.services.deepseek_client.httpx.AsyncClient", side_effect=client)

    async def test_tool_roundtrip_preserves_ids_arguments_and_reasoning(self):
        requests = []

        def handler(request):
            requests.append(request)
            if len(requests) == 1:
                return httpx.Response(200, json=completion(
                    content=None,
                    reasoning_content="Internal reasoning",
                    tool_calls=[{
                        "id": "call-1", "type": "function",
                        "function": {
                            "name": "get_application",
                            "arguments": json.dumps({"app_id": "HS00001"}),
                        },
                    }],
                    finish_reason="tool_calls",
                ))
            return httpx.Response(200, json=completion(content="Đã đọc hồ sơ"))

        messages = [
            ToolMessage(role="system", content="Use the supplied tools"),
            ToolMessage(role="user", content="Đọc HS00001"),
        ]
        definition = {
            "name": "get_application", "description": "Read one application",
            "parameters": {
                "type": "object", "properties": {"app_id": {"type": "string"}},
                "required": ["app_id"],
            },
        }
        client = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
        with self.transport(handler):
            first = await client.complete(messages, [definition])
            self.assertEqual(first.text, "")
            self.assertEqual(first.tool_calls[0].id, "call-1")
            self.assertEqual(first.tool_calls[0].arguments, {"app_id": "HS00001"})
            messages.extend([
                ToolMessage(
                    role="assistant", content=first.text, tool_calls=first.tool_calls,
                    provider_content=first.provider_content,
                ),
                ToolMessage(role="tool", tool_call_id="call-1", content='{"ok": true}'),
            ])
            second = await client.complete(messages, [])

        self.assertEqual(second.text, "Đã đọc hồ sơ")
        self.assertEqual(requests[0].headers["authorization"], "Bearer test-key")
        self.assertTrue(requests[0].url.path.endswith("/chat/completions"))
        first_payload = json.loads(requests[0].content)
        self.assertEqual(first_payload["model"], "deepseek-flash")
        self.assertEqual(first_payload["thinking"], {"type": "disabled"})
        self.assertEqual(first_payload["tool_choice"], "required")
        self.assertEqual(first_payload["tools"][0], {"type": "function", "function": definition})
        history = json.loads(requests[1].content)["messages"]
        self.assertEqual([item["role"] for item in history], ["system", "user", "assistant", "tool"])
        self.assertEqual(history[2]["reasoning_content"], "Internal reasoning")
        self.assertEqual(history[2]["tool_calls"][0]["id"], "call-1")
        self.assertEqual(history[3]["tool_call_id"], "call-1")
        self.assertEqual(json.loads(history[3]["content"]), {"ok": True})

    async def test_invoke_and_stream_return_visible_text(self):
        messages = [{"role": "user", "content": "Xin chào"}]
        client = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
        with self.transport(lambda request: httpx.Response(
            200, json=completion(content="Chào bạn", reasoning_content="Private reasoning")
        )):
            self.assertEqual(await client.ainvoke(messages), "Chào bạn")
            self.assertEqual("".join([part async for part in client.astream(messages)]), "Chào bạn")

    async def test_custom_base_url_keeps_version_prefix(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, json=completion())

        client = DeepSeekToolClient(
            api_key="test-key", model="deepseek-flash",
            base_url="https://api.deepseek.com/v1/",
        )
        with self.transport(handler):
            await client.complete([ToolMessage(role="user", content="Hi")], [])
        self.assertEqual(str(requests[0].url), "https://api.deepseek.com/v1/chat/completions")

    async def test_incomplete_or_empty_responses_are_rejected(self):
        for response in (
            completion(content="Partial text", finish_reason="length"),
            completion(content="Blocked text", finish_reason="content_filter"),
            completion(content="  "),
            {"choices": []},
        ):
            with self.subTest(response=response):
                client = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
                with self.transport(lambda request: httpx.Response(200, json=response)):
                    with self.assertRaises(ValueError):
                        await client.complete([ToolMessage(role="user", content="Hi")], [])

    async def test_tool_arguments_must_be_valid_json_objects(self):
        for arguments in ("{broken", "[]", '"text"', "null"):
            with self.subTest(arguments=arguments):
                response = completion(content=None, finish_reason="tool_calls", tool_calls=[{
                    "id": "call-1", "type": "function",
                    "function": {"name": "lookup", "arguments": arguments},
                }])
                client = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
                with self.transport(lambda request: httpx.Response(200, json=response)):
                    with self.assertRaises(ValueError):
                        await client.complete([ToolMessage(role="user", content="Hi")], [])

    async def test_http_error_exposes_status_code_without_recasting_as_answer(self):
        client = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
        with self.transport(lambda request: httpx.Response(
            401, json={"error": {"message": "Invalid API key"}}
        )):
            with self.assertRaises(httpx.HTTPStatusError) as raised:
                await client.complete([ToolMessage(role="user", content="Hi")], [])
        self.assertEqual(raised.exception.response.status_code, 401)
        self.assertEqual(raised.exception.code, 401)

    async def test_transient_server_error_retries_but_bad_request_does_not(self):
        for status, expected_calls in ((503, 2), (400, 1)):
            requests = []

            def handler(request):
                requests.append(request)
                if len(requests) == 1:
                    return httpx.Response(status, json={"error": {"message": "Provider error"}})
                return httpx.Response(200, json=completion())

            with self.subTest(status=status):
                client = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
                with self.transport(handler), patch(
                    "app.services.deepseek_client.asyncio.sleep", new=AsyncMock()
                ):
                    if status == 400:
                        with self.assertRaises(httpx.HTTPStatusError):
                            await client.complete([ToolMessage(role="user", content="Hi")], [])
                    else:
                        self.assertEqual(
                            (await client.complete([ToolMessage(role="user", content="Hi")], [])).text,
                            "Xin chào",
                        )
                self.assertEqual(len(requests), expected_calls)

    async def test_timeout_is_propagated(self):
        def handler(request):
            raise httpx.ReadTimeout("Read timed out", request=request)

        client = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
        with self.transport(handler):
            with self.assertRaises(TimeoutError):
                await client.complete([ToolMessage(role="user", content="Hi")], [])

    async def test_default_agent_route_maps_httpx_timeout_to_504(self):
        def handler(request):
            raise httpx.ReadTimeout("Read timed out", request=request)

        environment = {
            "LLM_API_KEY": "", "LLM_MODEL_NAME": "",
            "APP_API_KEY": "", "THIENLA_PASSWORD": "", "DEMO_AUTOFILL": "",
            "THIENLA_BEHIND_PROXY": "", "STAFF_TEST_ENABLED": "0",
        }
        with patch.dict(os.environ, environment), patch("app.db.exists", return_value=False), patch(
            "app.core.config.load_environment"
        ):
            from app import main

            model = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
            with patch.object(main, "configured_tool_client", return_value=model), patch.object(
                main, "load_environment"
            ), self.transport(handler):
                application = main.create_app(
                    backend_database=False, service_api_key="", web_password="", web_secret="test-secret"
                )
                with TestClient(application) as client:
                    response = client.post("/api/v1/agents/run", json={"message": "Xin chào"})
        self.assertEqual(response.status_code, 504, response.text)
        self.assertEqual(response.json()["detail"], "LLM request timed out")

    async def test_cancellation_propagates_to_transport(self):
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def handler(request):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        client = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
        with self.transport(handler):
            task = asyncio.create_task(client.complete([ToolMessage(role="user", content="Hi")], []))
            await asyncio.wait_for(started.wait(), timeout=1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(cancelled.is_set())

    def test_missing_credentials_fail_before_a_request(self):
        for key, model in (("", "deepseek-flash"), ("test-key", "")):
            with self.subTest(key_present=bool(key), model=model):
                with self.assertRaises(LLMNotConfiguredError):
                    DeepSeekToolClient(api_key=key, model=model).ensure_ready()


class LLMFactoryTests(unittest.TestCase):
    def configured(self, **environment):
        with patch.dict(os.environ, environment, clear=True), patch(
            "app.services.llm_factory.load_environment"
        ):
            return configured_tool_client()

    def test_api_key_uses_default_deepseek_model(self):
        client = self.configured(LLM_API_KEY="test-key")
        self.assertIsInstance(client, DeepSeekToolClient)
        self.assertEqual(client.model, "deepseek-flash")

    def test_explicit_deepseek_model_is_preserved(self):
        client = self.configured(LLM_API_KEY="test-key", LLM_MODEL_NAME="deepseek-v4-pro")
        self.assertIsInstance(client, DeepSeekToolClient)
        self.assertEqual(client.model, "deepseek-v4-pro")

    def test_custom_api_endpoint_is_preserved(self):
        client = self.configured(
            LLM_API_KEY="test-key", LLM_BASE_URL="https://api.deepseek.com/v1/",
        )
        self.assertEqual(client.base_url, "https://api.deepseek.com/v1")

    def test_missing_key_returns_unconfigured_client(self):
        self.assertIsInstance(
            self.configured(LLM_MODEL_NAME="deepseek-flash"), UnconfiguredToolLLMClient,
        )

    def test_incompatible_model_is_rejected(self):
        with self.assertRaises(ValueError):
            self.configured(LLM_API_KEY="test-key", LLM_MODEL_NAME="other-model")

    def test_default_agent_route_uses_the_configured_tool_client(self):
        environment = {
            "LLM_API_KEY": "", "LLM_MODEL_NAME": "",
            "APP_API_KEY": "", "THIENLA_PASSWORD": "", "DEMO_AUTOFILL": "",
            "THIENLA_BEHIND_PROXY": "", "STAFF_TEST_ENABLED": "0",
        }
        with patch.dict(os.environ, environment), patch("app.db.exists", return_value=False), patch(
            "app.core.config.load_environment"
        ):
            from app import main

            model = DeepSeekToolClient(api_key="test-key", model="deepseek-flash")
            with patch.object(main, "configured_tool_client", return_value=model), patch.object(
                main, "load_environment"
            ), patch.object(model, "_request", new=AsyncMock(return_value=completion(content="DeepSeek đã nối"))):
                application = main.create_app(
                    backend_database=False, service_api_key="", web_password="", web_secret="test-secret"
                )
                with TestClient(application) as client:
                    response = client.post("/api/v1/agents/run", json={"message": "Xin chào"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.text, "DeepSeek đã nối")
            self.assertIs(application.state.tool_llm_client, model)
            self.assertIs(application.state.agent_manager.get_agent("default").llm_client, model)


if __name__ == "__main__":
    unittest.main()
