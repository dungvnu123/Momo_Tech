from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from threading import Event
from time import monotonic
import unittest
from unittest.mock import patch

from app.observability.store import UsageStore


def record(**fields):
    return {"event": "llm_usage", "timestamp": "2026-11-30T10:00:00+00:00",
            "feature": "investigation", "model": "deepseek-flash", "run_id": "IR-case",
            "attempt": 1, "status_code": 200, "duration_ms": 12.5,
            "input_tokens": 100, "output_tokens": 20, "total_tokens": 120, **fields}


class UsageStoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(self.directory) / "usage.jsonl"

    def store(self, **options):
        store = UsageStore(self.path, **options)
        self.addCleanup(store.close)
        return store

    def test_private_payload_is_discarded_before_memory_and_disk_and_snapshots_are_copies(self):
        store = self.store()
        store.start()
        source = record(prompt="PRIVATE_PROMPT", api_key="PRIVATE_KEY", arguments={"secret": "PRIVATE_ARGS"},
                        provider_message="PRIVATE_PROVIDER", event_id={"private": "PRIVATE_EVENT"},
                        model={"private": "PRIVATE_MODEL"}, finish_reason="PRIVATE FINISH",
                        output_tokens=True, cache_hit_tokens=-1, duration_ms=float("nan"))
        store.record(source)
        source["run_id"] = "changed"
        view = store.snapshot()
        view["records"][0]["run_id"] = "external-mutation"
        store.close()
        saved = store.snapshot()["records"][0]
        self.assertEqual(saved["run_id"], "IR-case")
        self.assertIsNone(saved["model"])
        self.assertIsNone(saved["output_tokens"])
        self.assertIsNone(saved["cache_hit_tokens"])
        self.assertIsNone(saved["duration_ms"])
        self.assertNotIn("event_id", saved)
        self.assertNotIn("PRIVATE", self.path.read_text() + json.dumps(saved))
        self.assertEqual(len(saved["record_id"]), 32)

    def test_memory_is_bounded_and_unrelated_records_are_rejected(self):
        store = self.store(max_records=3)
        store.start()
        for number in range(8):
            store.record(record(response_id="response-" + str(number)))
        store.record({"event": "http_request", "prompt": "PRIVATE"})
        store.close()
        view = store.snapshot()
        self.assertEqual([r["response_id"] for r in view["records"]], ["response-5", "response-6", "response-7"])
        self.assertEqual(view["storage"]["evicted_records"], 5)
        self.assertEqual(view["storage"]["rejected_records"], 1)

    def test_rotation_and_restart_keep_bounded_recent_rows_with_stable_ids(self):
        store = self.store(max_records=20, max_bytes=1400, backup_count=2)
        store.start()
        for number in range(12):
            store.record(record(response_id="response-" + str(number)))
        store.close()
        files = list(Path(self.directory).glob("usage.jsonl*"))
        self.assertLessEqual(len(files), 3)
        self.assertTrue(all(path.stat().st_size <= 1400 for path in files))
        self.assertTrue((Path(self.directory) / "usage.jsonl.2").exists())
        disk_rows = []
        for path in [self.path.with_name("usage.jsonl.2"), self.path.with_name("usage.jsonl.1"), self.path]:
            disk_rows.extend(json.loads(line) for line in path.read_text().splitlines())
        restarted = self.store(max_records=3, max_bytes=1400, backup_count=2)
        restarted.start()
        reloaded = restarted.snapshot()["records"]
        self.assertEqual([r["record_id"] for r in reloaded], [r["record_id"] for r in disk_rows[-3:]])
        self.assertEqual([r["response_id"] for r in reloaded], [r["response_id"] for r in disk_rows[-3:]])

    def test_slow_disk_does_not_block_callbacks_and_full_queue_is_visible(self):
        entered, release = Event(), Event()
        store = self.store(queue_size=1, close_timeout=.02)
        original = store._append

        def slow(item):
            entered.set()
            release.wait(5)
            original(item)

        with patch.object(store, "_append", side_effect=slow):
            store.start()
            store.record(record(response_id="first"))
            self.assertTrue(entered.wait(1))
            started = monotonic()
            store.record(record(response_id="second"))
            store.record(record(response_id="third"))
            self.assertLess(monotonic() - started, .5)
            view = store.snapshot()
            self.assertEqual(len(view["records"]), 3)
            self.assertEqual(view["storage"]["queue_dropped_records"], 1)
            self.assertEqual(view["storage"]["dropped_records"], 1)
            self.assertTrue(view["storage"]["persistence_degraded"])
            started = monotonic()
            store.close()
            self.assertLess(monotonic() - started, .5)
            self.assertTrue(store.snapshot()["storage"]["shutdown_incomplete"])
            release.set()
            store._thread.join(1)
        self.assertEqual(store.snapshot()["storage"]["written_records"], 2)

    def test_write_failure_is_contained_and_memory_survives(self):
        store = self.store()
        store.start()
        with patch.object(store, "_append", side_effect=OSError("PRIVATE_DISK_FAILURE")):
            store.record(record())
            store.close()
        view = store.snapshot()
        self.assertEqual(len(view["records"]), 1)
        self.assertEqual(view["storage"]["io_errors"], 1)
        self.assertEqual(view["storage"]["dropped_records"], 1)
        self.assertFalse(view["storage"]["persistence_available"])
        self.assertTrue(view["storage"]["persistence_degraded"])
        self.assertNotIn("PRIVATE", json.dumps(view))

    def test_unwritable_start_is_fail_soft_and_instances_are_isolated(self):
        blocked = Path(self.directory) / "is-a-file"
        blocked.write_text("file")
        first = UsageStore(blocked / "usage.jsonl")
        self.addCleanup(first.close)
        first.start()
        first.record(record(run_id="first-app"))
        first.close()
        second = self.store()
        second.start()
        second.record(record(run_id="second-app"))
        second.close()
        self.assertFalse(first.snapshot()["storage"]["persistence_available"])
        self.assertEqual([r["run_id"] for r in first.snapshot()["records"]], ["first-app"])
        self.assertEqual([r["run_id"] for r in second.snapshot()["records"]], ["second-app"])

    def test_concurrent_callbacks_preserve_every_queued_record_without_duplicate_ids(self):
        store = self.store(queue_size=512)
        store.start()
        with ThreadPoolExecutor(max_workers=8) as executor:
            list(executor.map(lambda number: store.record(record(response_id="response-" + str(number))), range(200)))
        store.close()
        view = store.snapshot()
        self.assertEqual(view["storage"]["dropped_records"], 0)
        self.assertEqual(view["storage"]["written_records"], 200)
        self.assertEqual(len({r["record_id"] for r in view["records"]}), 200)
        self.assertEqual(len(self.path.read_text().splitlines()), 200)

    def test_restart_skips_malformed_data_and_sanitizes_loaded_rows(self):
        self.path.write_text(json.dumps({**record(), "record_id": "a" * 32, "prompt": "PRIVATE"})
                             + "\n{partial\n" + json.dumps({"event": "other", "secret": "PRIVATE"}) + "\n")
        store = self.store()
        store.start()
        view = store.snapshot()
        self.assertEqual(len(view["records"]), 1)
        self.assertEqual(view["records"][0]["record_id"], "a" * 32)
        self.assertEqual(view["storage"]["load_errors"], 2)
        self.assertTrue(view["storage"]["persistence_degraded"])
        self.assertNotIn("PRIVATE", json.dumps(view))

    def test_invalid_configuration_is_rejected_before_starting_a_writer(self):
        for options in ({"max_records": 0}, {"queue_size": False}, {"max_bytes": -1},
                        {"backup_count": -1}, {"close_timeout": float("inf")}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                UsageStore(self.path, **options)

    def test_memory_only_default_never_touches_files_and_lifecycle_does_not_restart(self):
        store = UsageStore(max_records=2)
        self.addCleanup(store.close)
        with patch("pathlib.Path.open", side_effect=AssertionError("Memory-only store must not open files")):
            store.start()
            store.record(record(response_id="one"))
            store.record(record(response_id="two"))
            store.record(record(response_id="three"))
            store.close()
            store.start()
        view = store.snapshot()
        self.assertEqual([r["response_id"] for r in view["records"]], ["two", "three"])
        self.assertFalse(view["storage"]["persistence_enabled"])
        self.assertFalse(view["storage"]["path_configured"])
        self.assertFalse(view["storage"]["persistence_available"])
        self.assertFalse(view["storage"]["persistence_degraded"])
        self.assertEqual(view["storage"]["dropped_records"], 0)
        self.assertIsNone(store._thread)

    def test_outside_started_lifecycle_retains_memory_and_counts_missing_persistence(self):
        store = self.store()
        store.record(record(response_id="before-start"))
        self.assertFalse(self.path.exists())
        store.start()
        store.record(record(response_id="inside-start"))
        store.close()
        store.record(record(response_id="after-close"))
        store.start()
        view = store.snapshot()
        self.assertEqual([r["response_id"] for r in view["records"]], ["before-start", "inside-start", "after-close"])
        self.assertEqual(view["storage"]["dropped_records"], 2)
        self.assertEqual(view["storage"]["written_records"], 1)
        self.assertTrue(view["storage"]["closed"])

    def test_queue_failure_is_contained_without_discarding_memory(self):
        store = self.store()
        store.start()
        with patch.object(store._queue, "put_nowait", side_effect=RuntimeError("PRIVATE_QUEUE_FAILURE")):
            store.record(record())
        view = store.snapshot()
        self.assertEqual(len(view["records"]), 1)
        self.assertEqual(view["storage"]["dropped_records"], 1)
        self.assertEqual(view["storage"]["queue_dropped_records"], 1)
        self.assertTrue(view["storage"]["persistence_degraded"])
        self.assertNotIn("PRIVATE", json.dumps(view))

    def test_a_record_larger_than_rotation_limit_stays_in_memory_and_does_not_grow_disk(self):
        store = self.store(max_bytes=50)
        store.start()
        store.record(record())
        store.close()
        view = store.snapshot()
        self.assertEqual(len(view["records"]), 1)
        self.assertEqual(view["storage"]["dropped_records"], 1)
        self.assertTrue(view["storage"]["persistence_degraded"])
        self.assertLessEqual(self.path.stat().st_size, 50)
