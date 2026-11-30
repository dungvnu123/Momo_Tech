import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import BackgroundTasks
from fastapi.testclient import TestClient
import httpx

from app.main import create_app
from app.observability.store import UsageStore
from app.services.deepseek_client import DeepSeekToolClient
from app.services.llm_usage import llm_feature, llm_trace
from app.services.tool_llm import ToolMessage


class ObservabilityIntegrationTests(unittest.TestCase):
    def application(self, root, store):
        model = DeepSeekToolClient(api_key="OFFLINE_TEST_KEY", model="offline-model")
        app = create_app(
            llm_client=model, tool_llm_client=model, backend_database=False,
            graph_database=root / "graph.db", ai_cache=root / "cache.db",
            pipeline_directory=root / "pipeline", service_api_key="", web_password="",
            usage_store=store,
        )

        async def complete(run_id):
            with llm_feature("investigation"), llm_trace(run_id=run_id):
                turn = await model.complete([ToolMessage(role="user", content="PRIVATE_CHAT_CONTENT")], [])
            return turn.text

        @app.post("/offline-completion")
        async def completion():
            return {"answer": await complete("IR-direct")}

        @app.post("/offline-background")
        async def background(tasks: BackgroundTasks):
            tasks.add_task(complete, "IR-background")
            return {"accepted": True}

        return app

    def test_mock_model_request_background_capture_and_restart_history(self):
        requests = []

        def handle(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={
                "id": "offline-response", "choices": [{"finish_reason": "stop", "message": {
                    "role": "assistant", "content": "Original answer",
                }}], "usage": {"prompt_tokens": 80, "completion_tokens": 10, "total_tokens": 90},
            })

        original = httpx.AsyncClient
        transport = httpx.MockTransport(handle)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "usage.jsonl"
            store = UsageStore(path)
            app = self.application(root, store)
            with patch("app.services.deepseek_client.httpx.AsyncClient",
                       side_effect=lambda *args, **kwargs: original(*args, **kwargs, transport=transport)):
                with TestClient(app) as client:
                    response = client.post("/offline-completion", headers={"X-Request-ID": "direct-request"})
                    self.assertEqual(response.json(), {"answer": "Original answer"})
                    self.assertEqual(client.post("/offline-background", headers={
                        "X-Request-ID": "background-request",
                    }).status_code, 200)
                    usage = client.get("/api/ai/observability/usage").json()
                    self.assertEqual(usage["summary"]["http_attempts"], 2)
                    self.assertEqual(usage["summary"]["tokens"]["total_tokens"]["total"], 180)
                    calls = client.get("/api/ai/observability/calls").json()["items"]
                    self.assertEqual({row["request_id"] for row in calls}, {"direct-request", "background-request"})
                    self.assertEqual({row["run_id"] for row in calls}, {"IR-direct", "IR-background"})
                    original_ids = {row["record_id"] for row in calls}
                    for _ in range(3):
                        self.assertEqual(client.get("/api/ai/observability/usage", params={
                            "trace_id": "IR-direct", "group_by": "run_id", "hours": 1,
                        }).json()["summary"]["http_attempts"], 1)
                    self.assertEqual(len(requests), 2)
            self.assertEqual(store.snapshot()["storage"]["written_records"], 2)
            persisted = path.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE_CHAT_CONTENT", persisted)
            self.assertNotIn("OFFLINE_TEST_KEY", persisted)
            self.assertEqual(requests[0]["messages"], [{"role": "user", "content": "PRIVATE_CHAT_CONTENT"}])
            self.assertNotIn("request_id", requests[0])
            with TestClient(self.application(root, UsageStore(path))) as client:
                history = client.get("/api/ai/observability/calls").json()
                self.assertEqual({row["record_id"] for row in history["items"]}, original_ids)
                self.assertEqual(history["storage"]["history_loaded_records"], 2)

    def test_storage_lifecycle_failures_leave_application_available(self):
        class BrokenStore:
            def start(self):
                raise OSError("PRIVATE_START_ERROR")

            def close(self):
                raise OSError("PRIVATE_CLOSE_ERROR")

        with TemporaryDirectory() as directory, self.assertLogs("app.llm.usage", level="WARNING") as logs:
            with TestClient(self.application(Path(directory), BrokenStore())) as client:
                self.assertEqual(client.get("/health").json()["status"], "ok")
        self.assertNotIn("PRIVATE_START_ERROR", "\n".join(logs.output))
        self.assertNotIn("PRIVATE_CLOSE_ERROR", "\n".join(logs.output))

    def test_disabled_store_is_explicit_and_health_still_works(self):
        with TemporaryDirectory() as directory:
            with TestClient(self.application(Path(directory), False)) as client:
                self.assertEqual(client.get("/health").status_code, 200)
                self.assertEqual(client.get("/api/ai/observability/usage").status_code, 503)


if __name__ == "__main__":
    unittest.main()
