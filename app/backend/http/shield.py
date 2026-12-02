import json

from fastapi import HTTPException
from pydantic import BaseModel, Field
from app import db
from .. import mock_ai as ai
from ..integration.reports import fallback_report
from ..knowledge.indicators import statuses
from .common import report_history_count


def graph_memory(tools, canonical):
    accounts = {key for key in canonical if key.startswith(("account:bank:", "account:momo:"))}
    if not accounts:
        return []
    # The same digits may be used by unrelated banks or wallets. Only use the full key for strong claims.
    numbers = sorted({key.rsplit(":", 1)[-1] for key in accounts})
    def read_keys(table, fields):
        if not db.has_table(tools.db, table):
            return {}
        rows = tools.q(f"SELECT to_type, upper(to_bank) AS bank, to_id, {fields} AS hits FROM {table} "
                       "WHERE to_id = ANY(?) GROUP BY to_type, upper(to_bank), to_id", numbers)
        result = {}
        for row in rows:
            if row["to_type"] == "bank":
                result[f"account:bank:{row['bank']}:{row['to_id']}"] = row["hits"]
            elif row["to_type"] == "momo_wallet":
                result["account:momo:" + row["to_id"]] = row["hits"]
        return result

    ring = read_keys("ring_accounts", "MAX(n_senders)")
    simo = read_keys("simo_list", "COUNT(*)")
    state = statuses(tools, sorted(accounts))
    out = []
    for key in sorted(accounts):
        labels = [text for on, text in (
            (state.get(key) == "verified", "Nhân viên đã xác minh là tài khoản lừa đảo"),
            (key in ring, f"Đã nhận tiền từ {ring.get(key)} hồ sơ vay của một đường dây đang điều tra"),
            (key in simo, "Nằm trong danh sách nghi gian lận SIMO (NHNN)")) if on]
        if labels:
            provider, number = key.rsplit(":", 2)[-2:]
            out.append({"id": number, "recipient_label": f"{'MoMo' if provider == 'momo' else provider} {number}", "labels": labels})
    return out


async def analyze_with_fallback(adapter, text):
    try:
        return await adapter.analyze_report(text)
    except Exception:
        # Keep the report available for review when the provider or its output fails.
        return fallback_report(text, mode="rules_fallback")


def register(app, tools, adapter, META):
    class ReportIn(BaseModel):
        text: str = Field(max_length=4000)


    @app.post("/api/shield/analyze")
    async def shield(body: ReportIn):
        if not body.text.strip():
            raise HTTPException(400, "Thiếu nội dung tin nhắn")
        text = body.text[:2000]
        res = await analyze_with_fallback(adapter, text)
        res["times_reported"] = report_history_count(tools, res)
        res["graph_memory"] = graph_memory(tools, res.get("canonical_indicators", []))
        known_recipient = bool(res["graph_memory"])
        if ((res["verdict"] == "safe" and (known_recipient or res["times_reported"]))
                or (res["verdict"] == "inconclusive" and known_recipient)):
            if res["verdict"] == "inconclusive":
                res.pop("assessment_status", None)
                res["reasons"] = []
            res["verdict"] = "suspicious"
            res["reasons"] = ["Có dấu vết trùng với dữ liệu đã ghi nhận. Hãy đối chiếu ngân hàng và người nhận trên biên lai."] + res["reasons"]
            res["advice"] = "Đừng chuyển tiền tới số này khi chưa gọi xác minh qua kênh chính thức."
        return res


    @app.get("/api/shield/samples")
    def shield_samples():
        # gen_data.py reserves TB + four digits for synthetic examples. Live staff/wallet submissions have other IDs.
        rows = tools.q("SELECT report_id, raw_text, analysis FROM reports WHERE report_id ~ '^TB[0-9]{4}$' ORDER BY report_id")
        pick, seen = [], set()
        for r in rows:   # chọn mẫu đa dạng theo KẾT QUẢ phân tích (không dùng đáp án)
            an = json.loads(r["analysis"])
            key = ("injection" if ai.INJECTION.search(ai.plain(r["raw_text"])) else
                   "victim" if an["reporter_is_victim"] else an["verdict"])
            if key not in seen:
                seen.add(key); pick.append({"label": {"scam": "Tin đòi chuyển tiền", "safe": "Tin chính thức", "victim": "Người bị hại kể lại",
                                                      "injection": "Tin có câu lừa AI", "suspicious": "Tin đáng ngờ"}[key], "text": r["raw_text"]})
        return pick
