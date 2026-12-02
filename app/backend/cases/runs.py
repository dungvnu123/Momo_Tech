import asyncio
import json
from copy import deepcopy
from uuid import uuid4

from app import db
from app.services.llm_usage import llm_trace

TERMINAL = ("completed", "failed", "interrupted")
_tasks: set = set()   # giữ tham chiếu task nền (asyncio chỉ giữ weakref)


def mark_interrupted(store):
    if db.has_table(store.db, "investigation_runs"):
        store.run("UPDATE investigation_runs SET status='interrupted', error_code='process_restarted', finished_at=now() "
                  "WHERE status='running'")


def get_run(store, run_id):
    rows = store.q("SELECT run_id, alert_id, status, mode, error_code, version_id, kind, drop_family AS drop, base_version_id, as_of, "
                   "created_at::text AS created_at, "
                   "finished_at::text AS finished_at, result FROM investigation_runs WHERE run_id=?", run_id)
    if not rows:
        return None
    run = rows[0]
    run["result"] = json.loads(run["result"]) if run["result"] else None
    return run


def list_runs(store, alert_id, *, kind="investigation"):
    return store.q("SELECT run_id, status, mode, error_code, version_id, kind, drop_family AS drop, base_version_id, as_of, "
                   "created_at::text AS created_at, finished_at::text AS finished_at FROM investigation_runs "
                   "WHERE alert_id=? AND kind=? ORDER BY created_at DESC LIMIT 20", alert_id, kind)


def events_after(store, run_id, after):
    return store.q("SELECT seq, payload FROM investigation_events WHERE run_id=? AND seq>? ORDER BY seq", run_id, after)


async def _execute(store, adapter, alert, run_id, *, whatif=None, base_case=None, base_version_id=None):
    seq, status, mode, result, error = 0, "failed", None, None, None
    try:
        with llm_trace(run_id=run_id, alert_id=alert["alert_id"]):
            events = adapter.explain_what_if(alert, whatif, base_case, base_version_id) if whatif is not None else adapter.investigate(alert)
            async for event in events:
                if whatif is not None and event.get("type") == "case":
                    event = {**event, "case": {**event["case"], "run_id": run_id, "base_version_id": base_version_id,
                                               "as_of": alert["ts"], "kind": "what_if"}}
                seq += 1
                store.run("INSERT INTO investigation_events (run_id, seq, payload) VALUES (?,?,?)",
                          run_id, seq, json.dumps(event, ensure_ascii=False))
                if event.get("type") == "case":
                    case = event["case"]
                    result, mode = case, case.get("mode")
                    status = "completed" if case.get("status", "completed") == "completed" else "failed"
                    error = None if status == "completed" else case.get("reason") or "incomplete"
    except Exception as exc:   # không lộ chi tiết lỗi provider ra ngoài, chỉ mã an toàn
        error = type(exc).__name__
    if result is None and error is None:
        error = "no_result"
    store.run("UPDATE investigation_runs SET status=?, mode=?, error_code=?, result=?, version_id=?, finished_at=now() "
              "WHERE run_id=?", status, mode, error, json.dumps(result, ensure_ascii=False) if result else None,
              (result or {}).get("version_id"), run_id)   # version_id: phiên bản đã lưu để nhân viên xác minh


def start_run(store, adapter, alert, *, whatif=None, base_case=None, base_version_id=None):
    kind = "what_if" if whatif is not None else "investigation"
    drop = whatif["family"] if whatif is not None else None
    snapshot = {"alert": alert, "what_if": whatif, "base_case": base_case}
    for _ in range(2):
        run_id = "IR" + uuid4().hex
        created = store.q("INSERT INTO investigation_runs "
                          "(run_id, alert_id, status, kind, drop_family, base_version_id, as_of, input_snapshot) "
                          "VALUES (?,?,'running',?,?,?,?,?) ON CONFLICT DO NOTHING RETURNING run_id",
                          run_id, alert["alert_id"], kind, drop, base_version_id, alert["ts"],
                          json.dumps(snapshot, ensure_ascii=False))
        if created:
            break
        running = store.q("SELECT run_id FROM investigation_runs WHERE alert_id=? AND kind=? "
                          "AND drop_family IS NOT DISTINCT FROM ? AND base_version_id IS NOT DISTINCT FROM ? "
                          "AND status='running'", alert["alert_id"], kind, drop, base_version_id)
        if running:
            return get_run(store, running[0]["run_id"]), False
    else:
        raise RuntimeError("run_creation_conflict")
    task = asyncio.get_running_loop().create_task(_execute(store, adapter, deepcopy(alert), run_id,
        whatif=deepcopy(whatif), base_case=deepcopy(base_case), base_version_id=base_version_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return get_run(store, run_id), True


async def stream(store, run_id, after=0, poll=0.4):
    while True:
        for row in events_after(store, run_id, after):
            after = row["seq"]
            yield f"id: {after}\ndata: {row['payload']}\n\n"
        run = get_run(store, run_id)
        if run is None or run["status"] in TERMINAL:
            if not events_after(store, run_id, after):
                status = run["status"] if run else "missing"
                yield f"event: end\ndata: {json.dumps({'status': status, 'error_code': run and run['error_code']})}\n\n"
                return
            continue
        await asyncio.sleep(poll)
