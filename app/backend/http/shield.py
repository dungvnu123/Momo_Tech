import json

from fastapi import HTTPException
from pydantic import BaseModel, Field
from app import db
from .. import mock_ai as ai
from .common import times_reported


def graph_memory(tools, numbers):
    """"Đồ thị là trí nhớ": số tài khoản/ví AI trích ra đã xuất hiện ở đâu trong hệ thống. Khớp theo DÃY SỐ (tin nhắn
    thường không ghi đúng ngân hàng) → nhãn nói rõ "cùng dãy số". Không lộ mã vụ/số hồ sơ cho người dùng công khai."""
    from ..knowledge.indicators import statuses
    numbers = sorted({n for n in numbers if n})
    if not numbers:
        return []
    ring = {r["to_id"]: r["n"] for r in tools.q(
        "SELECT to_id, MAX(n_senders) AS n FROM ring_accounts WHERE to_id = ANY(?) GROUP BY to_id", numbers)}         if db.has_table(tools.db, "ring_accounts") else {}
    simo = {r["to_id"] for r in tools.q("SELECT DISTINCT to_id FROM simo_list WHERE to_id = ANY(?)", numbers)}         if db.has_table(tools.db, "simo_list") else set()
    state = statuses(tools, ["number:" + n for n in numbers])
    out = []
    for n in numbers:
        labels = [text for on, text in (
            (state.get("number:" + n) == "verified", "Nhân viên đã xác minh là tài khoản lừa đảo"),
            (n in ring, f"Đã nhận tiền từ {ring.get(n)} hồ sơ vay của một đường dây đang điều tra"),
            (n in simo, "Nằm trong danh sách nghi gian lận SIMO (NHNN)")) if on]
        if labels:
            out.append({"id": n, "labels": labels})
    return out


def register(app, tools, adapter, META):
    class ReportIn(BaseModel):
        text: str = Field(max_length=4000)


    @app.post("/api/shield/analyze")
    async def shield(body: ReportIn):
        if not body.text.strip():
            raise HTTPException(400, "Thiếu nội dung tin nhắn")
        text = body.text[:2000]
        try:
            res = await adapter.analyze_report(text)
        except Exception:   # AI lỗi/quá giờ → vẫn trả lời bằng luật, ghi rõ chế độ (không để khách chờ trắng tay)
            res = {**ai.analyze_report(text), "mode": "rules_fallback"}
        ind = res["indicators"]
        ids = ind["accounts"] + ind["phones"]
        res["times_reported"] = times_reported(tools, ids)
        res["graph_memory"] = graph_memory(tools, ids)
        if res["verdict"] == "safe" and (res["graph_memory"] or res["times_reported"]):
            # tin nhắn nghe vô hại nhưng số tài khoản đã có tiền sử → không để chữ "an toàn" che mất trí nhớ của đồ thị
            res["verdict"] = "suspicious"
            res["reasons"] = ["Nội dung có vẻ bình thường, nhưng số tài khoản/ví trong tin đã có tiền sử trong hệ thống"] + res["reasons"]
            res["advice"] = "Đừng chuyển tiền tới số này khi chưa gọi xác minh qua kênh chính thức."
        return res


    @app.get("/api/shield/samples")
    def shield_samples():
        rows = tools.q("SELECT report_id, raw_text, analysis FROM reports ORDER BY report_id")
        pick, seen = [], set()
        for r in rows:   # chọn mẫu đa dạng theo KẾT QUẢ phân tích (không dùng đáp án)
            an = json.loads(r["analysis"])
            key = ("injection" if ai.INJECTION.search(ai.plain(r["raw_text"])) else
                   "victim" if an["reporter_is_victim"] else an["verdict"])
            if key not in seen:
                seen.add(key); pick.append({"label": {"scam": "Tin đòi chuyển tiền", "safe": "Tin chính thức", "victim": "Người bị hại kể lại",
                                                      "injection": "Tin có câu lừa AI", "suspicious": "Tin đáng ngờ"}[key], "text": r["raw_text"]})
        return pick
