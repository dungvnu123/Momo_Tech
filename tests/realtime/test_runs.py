import os
import time
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import create_app
from .fixtures import RealtimeFixture


class RunAndPagingTests(RealtimeFixture):
    """Đợt 2: phiên điều tra bền vững (không chạy trùng, nối lại được, xem lịch sử) + phân trang ổn định."""

    def http(self):
        with patch.dict(os.environ, {"AI_REALTIME_ENABLED": "0", "LLM_API_KEY": ""}):
            application = create_app(backend_database=self.fixture.database, graph_database=self.graph,
                                     service_api_key="", web_password="")   # không key → thám tử luật, không gọi model
        return self.enterContext(TestClient(application))

    def sse(self, client, url, **headers):
        events = []
        with client.stream("GET", url, headers=headers) as response:
            for block in response.iter_text():
                events.append(block)
        text = "".join(events)
        ids = [int(line[4:]) for line in text.splitlines() if line.startswith("id: ")]
        return ids, text

    def test_run_is_persisted_not_duplicated_and_resumable(self):
        client = self.http()
        self.store.run("INSERT INTO investigation_runs (run_id, alert_id, status) VALUES ('IRbusy','AL1','running')")
        busy = client.post("/api/alerts/AL1/investigation-runs")
        self.assertEqual((busy.status_code, busy.json()["run_id"]), (200, "IRbusy"))   # đang chạy → không tạo run thứ 2
        self.store.run("UPDATE investigation_runs SET status='interrupted' WHERE run_id='IRbusy'")
        created = client.post("/api/alerts/AL1/investigation-runs")
        self.assertEqual(created.status_code, 202, created.text)
        run_id = created.json()["run_id"]
        for _ in range(50):
            run = client.get(f"/api/investigation-runs/{run_id}").json()
            if run["status"] != "running":
                break
            time.sleep(0.1)
        self.assertIn(run["status"], ("completed", "failed"))
        ids, text = self.sse(client, f"/api/investigation-runs/{run_id}/events")
        self.assertEqual(ids, list(range(1, len(ids) + 1)))
        self.assertIn("event: end", text)
        tail, _ = self.sse(client, f"/api/investigation-runs/{run_id}/events", **{"Last-Event-ID": str(ids[-1] - 1)})
        self.assertEqual(tail, [ids[-1]])   # nối lại: chỉ nhận phần còn thiếu, không chạy lại model
        history = client.get("/api/alerts/AL1/investigation-runs").json()
        self.assertEqual({r["run_id"] for r in history}, {"IRbusy", run_id})

    def test_alert_cursor_pages_without_duplicates_or_gaps(self):
        for i in range(5):
            self.store.run("INSERT INTO alerts (alert_id,cid,ts,app_ids,signals,n_pending,priority,latest,day,severity,title,size) "
                           "VALUES (?,?,?,?,?,0,?,TRUE,'2026-11-01','cao','t',1)",
                           f"AP{i}", f"CP{i}", f"2026-11-01T10:0{i}:00", '["A"]', "[]", 5 if i < 3 else 7)
        client = self.http()
        for sort in ("priority", "time", "confidence", "size"):
            seen, cursor = [], ""
            while True:
                page = client.get(f"/api/alerts?sort={sort}&limit=2&cursor={cursor}").json()
                seen += [a["alert_id"] for a in page["items"]]
                if not page["has_more"]:
                    break
                cursor = page["next_cursor"]
            self.assertEqual(sorted(seen), sorted(["AL1"] + [f"AP{i}" for i in range(5)]), sort)
        self.assertEqual(client.get("/api/alerts?cursor=xx").status_code, 422)

    def test_ai_event_list_pages_by_sequence(self):
        client = self.http()
        for i in range(3):
            self.store.run("INSERT INTO ai_events (event_id,kind,source_id,app_id,occurred_at,payload,status) "
                           "VALUES (?, 'loan', ?, 'A', '2026-11-01T09:00:00', '{}', ?)", f"E{i}", f"KL{i}", "failed" if i == 1 else "pending")
        page1 = client.get("/api/ai/realtime/events?limit=2").json()
        page2 = client.get(f"/api/ai/realtime/events?limit=2&before={page1[-1]['sequence']}").json()
        self.assertEqual([e["event_id"] for e in page1 + page2], ["E2", "E1", "E0"])
        failed = client.get("/api/ai/realtime/events?status=failed").json()
        self.assertEqual([e["event_id"] for e in failed], ["E1"])

    def test_expired_worker_cannot_overwrite_new_owner(self):
        from app.ai.realtime import jobs
        self.store.run("INSERT INTO ai_events (event_id,kind,source_id,app_id,occurred_at,payload) "
                       "VALUES ('E1','loan','KL1','A','2026-11-01T09:00:00','{}')")
        a = jobs.claim(self.store)
        self.store.run("UPDATE ai_events SET lease_until=now()-interval '1 second' WHERE event_id='E1'")   # A treo quá lease
        b = jobs.claim(self.store)
        self.assertEqual((a["event_id"], b["event_id"], b["attempts"]), ("E1", "E1", 2))
        self.assertFalse(jobs.owns(self.store, a))
        jobs.finish(self.store, a, {"by": "A"})   # A tỉnh lại, ghi muộn → không có tác dụng
        jobs.fail(self.store, a, RuntimeError())
        self.assertEqual(self.store.q("SELECT status FROM ai_events WHERE event_id='E1'")[0]["status"], "running")   # vẫn của B
        jobs.finish(self.store, b, {"by": "B"})
        row = self.store.q("SELECT status, result FROM ai_events WHERE event_id='E1'")[0]
        self.assertEqual((row["status"], row["result"]), ("completed", '{"by": "B"}'))

    def test_inconclusive_ai_result_keeps_existing_definitive_verdict(self):
        from app.backend.cases.repository import persist_case
        alert = self.store.alert("AL1")
        self.store.run("INSERT OR REPLACE INTO cases VALUES ('AL1','C1','fraud_ring','[\"A\"]','[]','{}')")
        persist_case(self.store, alert, {"verdict": "inconclusive", "confidence": 0, "members": [], "victims": [], "run_id": "r-ai"})
        self.assertEqual(self.store.q("SELECT verdict FROM cases WHERE alert_id='AL1'")[0]["verdict"], "fraud_ring")
        self.assertEqual(self.store.q("SELECT COUNT(*) AS n FROM case_versions WHERE alert_id='AL1'")[0]["n"] >= 1, True)   # bản AI vẫn lưu
        persist_case(self.store, alert, {"verdict": "benign", "confidence": 0.8, "members": [], "victims": [], "run_id": "r-ai-2"})
        self.assertEqual(self.store.q("SELECT verdict FROM cases WHERE alert_id='AL1'")[0]["verdict"], "benign")   # kết luận chắc chắn thì cập nhật
