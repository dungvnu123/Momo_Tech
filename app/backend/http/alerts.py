import base64
import json
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict
from typing import Literal
from app import db
from ..cases import runs
from ..evidence import robustness
from ..store import mask
from .common import alert_row


class WhatIfRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    drop: Literal["ip"]


def register(app, tools, adapter, META):
    SORTS = {"priority": "priority DESC, ts DESC", "time": "ts DESC", "confidence": "COALESCE(case_conf, confidence) DESC, priority DESC",
             "size": "size DESC, priority DESC"}
    # Khoá phân trang theo từng kiểu sắp xếp (đều giảm dần) + alert_id làm khoá phụ → cursor ổn định khi có cảnh báo mới
    KEYS = {"priority": ["COALESCE(priority, 0)", "ts"], "time": ["ts"],
            "confidence": ["COALESCE(case_conf, confidence, 0)", "COALESCE(priority, 0)"],
            "size": ["COALESCE(size, 0)", "COALESCE(priority, 0)"]}   # COALESCE: NULL làm hỏng so sánh theo dòng


    @app.get("/api/alerts")
    def alerts(day: str = "", date_from: str = "", date_to: str = "", severity: str = "", kind: str = "", verdict: str = "",
               min_conf: float = 0, latest: bool = True, q: str = "", sort: str = "priority", limit: int = 200,
               hour_from: int = 0, hour_to: int = 24, cursor: str = ""):
        limit = max(1, min(limit, 500))
        sort = sort if sort in SORTS else "priority"
        hour_from, hour_to = max(0, min(hour_from, 24)), max(0, min(hour_to, 24))
        where, p = ["1=1"], []
        if hour_from > 0 or hour_to < 24:   # khung giờ trong ngày [hour_from, hour_to)
            where.append("CAST(substr(ts, 12, 2) AS INT) >= ? AND CAST(substr(ts, 12, 2) AS INT) < ?"); p += [hour_from, hour_to]
        if day:
            where.append("day = ?"); p.append(day)
        if date_from:
            where.append("day >= ?"); p.append(date_from)
        if date_to:
            where.append("day <= ?"); p.append(date_to)
        if severity:
            s = severity.split(","); where.append(f"severity IN ({','.join('?' * len(s))})"); p += s
        if kind:
            where.append("kind = ?"); p.append(kind)
        if verdict:
            v = verdict.split(",")
            where.append("(" + " OR ".join("verdict IS NULL" if x == "none" else "verdict = ?" for x in v) + ")")
            p += [x for x in v if x != "none"]
        if min_conf:
            where.append("COALESCE(case_conf, confidence) >= ?"); p.append(min_conf)
        if latest:
            where.append("latest")
        if q:
            where.append("(cid LIKE ? OR app_ids LIKE ? OR title LIKE ?)"); p += [f"%{q}%"] * 3
        w = " AND ".join(where)
        total = tools.q(f"SELECT COUNT(*) n FROM alerts WHERE {w}", *p)[0]["n"]
        keys = KEYS[sort] + ["alert_id"]
        page_where, page_p = w, list(p)
        if cursor:
            try:
                values = json.loads(base64.urlsafe_b64decode(cursor.encode()))
                assert isinstance(values, list) and len(values) == len(keys)
            except Exception:
                raise HTTPException(422, "cursor không hợp lệ") from None
            page_where += f" AND ({', '.join(keys)}) < ({', '.join('?' * len(keys))})"
            page_p += values
        order = ", ".join(k + " DESC" for k in keys)
        cols = ", ".join(f"{k} AS _k{i}" for i, k in enumerate(keys))
        rows = tools.q(f"SELECT *, {cols} FROM alerts WHERE {page_where} ORDER BY {order} LIMIT ?", *page_p, limit + 1)
        more, rows = len(rows) > limit, rows[:limit]
        nxt = base64.urlsafe_b64encode(json.dumps([rows[-1][f"_k{i}"] for i in range(len(keys))]).encode()).decode() \
            if more and rows else None
        items = [alert_row({k: v for k, v in r.items() if not k.startswith("_k")}) for r in rows]
        from app.engine.engine import at_stake
        ids = sorted({x for it in items for x in it["app_ids"]})
        by_id = {a["app_id"]: a for a in tools.q(
            "SELECT * FROM apps WHERE app_id = ANY(?)", ids)} if ids else {}
        for it in items:   # người duyệt thấy ngay vụ nào còn cứu được nhiều tiền nhất
            it["at_stake"] = at_stake([by_id[x] for x in it["app_ids"] if x in by_id], it["ts"])
            # Độ vững chỉ tính trên cột đã có (signals, n_reports) → không truy vấn thêm
            it["robustness"] = robustness.robustness(it["signals"], it.get("n_reports") or 0)["label"] \
                if it.get("kind") == "cluster" else None
        return {"total": total, "items": items, "has_more": more, "next_cursor": nxt}


    @app.get("/api/alerts/days")
    def alert_days():
        return tools.q("SELECT day, COUNT(*) n, COUNT(*) FILTER (WHERE severity='khan') khan, COUNT(*) FILTER (WHERE severity='cao') cao, "
                       "COUNT(*) FILTER (WHERE severity='tb') tb "
                       "FROM alerts GROUP BY day ORDER BY day")


    @app.get("/api/alerts/hours")
    def alert_hours(day: str = ""):
        """Số cảnh báo theo giờ trong ngày (0–23); có `day` thì chỉ tính ngày đó."""
        rows = tools.q("SELECT CAST(substr(ts, 12, 2) AS INT) h, COUNT(*) n, COUNT(*) FILTER (WHERE severity='khan') khan, "
                       "COUNT(*) FILTER (WHERE severity='cao') cao, COUNT(*) FILTER (WHERE severity='tb') tb "
                       "FROM alerts WHERE (?::text = '' OR day = ?) GROUP BY h", day, day)
        by = {r["h"]: r for r in rows}
        return [by.get(h, {"h": h, "n": 0, "khan": 0, "cao": 0, "tb": 0}) for h in range(24)]


    LABEL = {"dev": "Thiết bị", "ref": "SĐT tham chiếu", "ip": "Dải IP", "sim": "Lô SIM", "rcv": "Nơi nhận tiền", "rpt": "Tin báo"}


    @app.get("/api/alerts/{aid}")
    def alert_detail(aid: str):
        a = tools.alert(aid)
        if not a:
            raise HTTPException(404, "Không thấy cảnh báo")
        hist = tools.q("SELECT alert_id, ts, title, severity FROM alerts WHERE cid=? ORDER BY ts", a["cid"]) if a["cid"] else []
        from ..evidence.links import alert_links
        rows, keys, reported, flows = alert_links(tools, a)
        nodes, edges = [], []
        for r in rows:
            nodes.append({"data": {"id": r["app_id"], "label": r["app_id"], "kind": "app", "status": r["status"],
                                   "name": r["full_name"], "phone": mask(r["phone"]), "amount": int(r["amount"])}})
        hit = set().union(*reported.values()) if reported else set()
        for (kind, val), members in keys.items():
            nid = f"{kind}:{val}"
            if len(members) < 2 and nid not in hit:
                continue
            nodes.append({"data": {"id": nid, "label": f"{LABEL[kind]}\n{mask(val) if kind in ('ref', 'rcv') else val[-8:]}", "kind": kind}})
            edges += [{"data": {"id": f"{nid}>{m}", "source": m, "target": nid}} for m in members]
        for rid, targets in reported.items():
            if targets:
                nodes.append({"data": {"id": f"rpt:{rid}", "label": f"{LABEL['rpt']}\n{rid}", "kind": "rpt"}})
                edges += [{"data": {"id": f"rpt:{rid}>{t}", "source": f"rpt:{rid}", "target": t, "kind": "rpt"}} for t in sorted(targets)]
        case = tools.q("SELECT body FROM cases WHERE alert_id=?", aid)
        return {"alert": {k: v for k, v in a.items() if k != "wallets"}, "graph": nodes + edges, "money_flow": flows["summary"],
                "history": hist, "case": json.loads(case[0]["body"]) if case else None}


    def cluster_alert(aid):
        a = tools.alert(aid)
        if not a:
            raise HTTPException(404, "Không thấy cảnh báo")
        if (a.get("kind") or "cluster") != "cluster":
            raise HTTPException(409, "Cảnh báo này không có dấu hiệu nhóm để thử bỏ")
        return a

    @app.get("/api/alerts/{aid}/robustness")
    def alert_robustness(aid: str):
        """Độ vững của cảnh báo: bỏ lần lượt từng nhóm dấu hiệu, xem còn đủ căn cứ không. Chỉ đọc, không gọi AI."""
        a = cluster_alert(aid)
        return {"alert_id": aid, **robustness.robustness(a["signals_on"], a.get("n_reports") or 0)}

    @app.get("/api/alerts/{aid}/what-if")
    def alert_what_if(aid: str, drop: str):
        """Phân tích thử trên bản sao khi bỏ một nhóm dấu hiệu — dữ liệu và kết luận gốc không đổi."""
        if drop not in robustness.FAMILIES:
            raise HTTPException(422, "Dấu hiệu không hỗ trợ bỏ thử")
        a = cluster_alert(aid)
        from ..evidence.links import alert_links
        _, keys, reported, _ = alert_links(tools, a)
        return {"alert_id": aid, "app_ids": a["app_ids"], "as_of": a["ts"],
                **robustness.what_if(a["signals_on"], a.get("n_reports") or 0, a["app_ids"], keys, drop, reported=reported)}


    @app.get("/api/apps/{app_id}")
    def app_timeline(app_id: str, as_of: str = ""):
        if as_of:
            from datetime import datetime
            try:
                datetime.fromisoformat(as_of)
            except ValueError:
                raise HTTPException(400, "as_of sai định dạng") from None
        r = tools.timeline(app_id, as_of or None)
        if not r:
            raise HTTPException(404, "Không thấy hồ sơ")
        return r


    SSE = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}

    @app.post("/api/alerts/{aid}/what-if-runs")
    async def create_what_if_run(aid: str, body: WhatIfRunIn, request: Request):
        from ..staff.sessions import actor
        actor(request, tools, "investigator")
        a = cluster_alert(aid)
        if "ip" not in robustness.present_families(a["signals_on"]):
            raise HTTPException(409, "Cảnh báo không có dấu hiệu chung IP để phân tích thử")
        if "input_snapshot" not in db.table_columns(tools.db, "investigation_runs"):
            raise HTTPException(503, "Chưa có bảng phiên phân tích thử — chạy migrate")
        from ..evidence.links import alert_links
        # Pin the comparison version before starting the background task.
        base = tools.q("SELECT version_id, body FROM case_versions WHERE alert_id=? "
                       "ORDER BY created_at DESC, version_id DESC LIMIT 1", aid)
        base_version_id = base[0]["version_id"] if base else None
        base_case = json.loads(base[0]["body"]) if base else None
        if base_case is None:
            old = tools.q("SELECT body FROM cases WHERE alert_id=?", aid)
            base_case = json.loads(old[0]["body"]) if old else None
        _, keys, reported, _ = alert_links(tools, a)
        whatif = {"app_ids": list(a["app_ids"]), "as_of": a["ts"],
                  **robustness.what_if(a["signals_on"], a.get("n_reports") or 0, a["app_ids"], keys, body.drop,
                                      reported=reported)}
        run, created = runs.start_run(tools, adapter, a, whatif=whatif, base_case=base_case, base_version_id=base_version_id)
        response = {k: run[k] for k in ("run_id", "alert_id", "status", "kind", "drop", "base_version_id", "as_of")}
        response["events_url"] = f"/api/investigation-runs/{run['run_id']}/events"
        return JSONResponse(response, status_code=202 if created else 200)

    @app.post("/api/alerts/{aid}/investigation-runs")
    async def create_run(aid: str, request: Request):
        from ..staff.sessions import actor
        actor(request, tools, "investigator")
        a = tools.alert(aid)
        if not a:
            raise HTTPException(404, "Không thấy cảnh báo")
        if not db.has_table(tools.db, "investigation_runs"):
            raise HTTPException(503, "Chưa có bảng phiên điều tra — chạy migrate")
        run, created = runs.start_run(tools, adapter, a)
        body = {**{k: run[k] for k in ("run_id", "alert_id", "status")}, "events_url": f"/api/investigation-runs/{run['run_id']}/events"}
        return JSONResponse(body, status_code=202 if created else 200)

    @app.get("/api/alerts/{aid}/investigation-runs")
    def alert_runs(aid: str):
        return runs.list_runs(tools, aid)

    @app.get("/api/investigation-runs/{run_id}")
    def get_run(run_id: str):
        run = runs.get_run(tools, run_id)
        if not run:
            raise HTTPException(404, "Không thấy phiên điều tra")
        return run

    @app.get("/api/investigation-runs/{run_id}/events")
    async def run_events(run_id: str, request: Request, after: int = 0):
        if not runs.get_run(tools, run_id):
            raise HTTPException(404, "Không thấy phiên điều tra")
        last = request.headers.get("last-event-id", "")   # trình duyệt tự gửi khi kết nối lại
        start = int(last) if last.isdigit() else max(0, after)
        return StreamingResponse(runs.stream(tools, run_id, start), media_type="text/event-stream", headers=SSE)

    @app.get("/api/alerts/{aid}/investigate")
    async def investigate(aid: str, request: Request):
        """Tương thích ngược: tạo (hoặc nối vào) phiên chạy rồi stream nó — kết quả vẫn được lưu như phiên thường."""
        from ..staff.sessions import actor
        actor(request, tools, "investigator")
        a = tools.alert(aid)
        if not a:
            raise HTTPException(404, "Không thấy cảnh báo")
        if not db.has_table(tools.db, "investigation_runs"):   # DB chưa migrate (chỉ có dữ liệu điều tra) → stream trực tiếp như cũ
            async def direct():
                async for ev in adapter.investigate(a):
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            return StreamingResponse(direct(), media_type="text/event-stream", headers=SSE)
        run, _ = runs.start_run(tools, adapter, a)

        async def legacy():   # client cũ chỉ đọc data, không cần id/end
            async for chunk in runs.stream(tools, run["run_id"]):
                if chunk.startswith("id: "):
                    yield chunk.split("\n", 1)[1]
        return StreamingResponse(legacy(), media_type="text/event-stream", headers=SSE)
