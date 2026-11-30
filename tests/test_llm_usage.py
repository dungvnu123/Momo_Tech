import asyncio
import unittest

from app.services.llm_usage import llm_feature, record_usage


class UsageMetadataTests(unittest.IsolatedAsyncioTestCase):
    def record(self, payload=None, response=None):
        return record_usage(payload or {"model": "test-model"}, response, status_code=200, attempt=1, duration_ms=1)

    async def test_feature_labels_do_not_leak_between_concurrent_requests(self):
        ready = asyncio.Event()

        async def request(feature):
            with llm_feature(feature):
                ready.set()
                await asyncio.sleep(0)
                return self.record()["feature"]

        with self.assertLogs("app.llm.usage", level="INFO"):
            first = asyncio.create_task(request("shield"))
            await ready.wait()
            second = asyncio.create_task(request("investigation"))
            self.assertEqual(await asyncio.gather(first, second), ["shield", "investigation"])
            self.assertEqual(self.record()["feature"], "text")

    async def test_invalid_usage_metadata_never_becomes_a_prompt_log(self):
        response = {
            "id": "private response with spaces",
            "choices": [{"finish_reason": {"private_text": "DO_NOT_LOG"}}],
            "usage": {"prompt_tokens": "unknown", "completion_tokens": True, "total_tokens": -1},
        }
        with self.assertLogs("app.llm.usage", level="INFO") as logs:
            result = self.record(response=response)
        self.assertIsNone(result["response_id"])
        self.assertIsNone(result["finish_reason"])
        self.assertIsNone(result["input_tokens"])
        self.assertIsNone(result["output_tokens"])
        self.assertIsNone(result["total_tokens"])
        self.assertNotIn("DO_NOT_LOG", "\n".join(logs.output))
        self.assertNotIn("private response", "\n".join(logs.output))
