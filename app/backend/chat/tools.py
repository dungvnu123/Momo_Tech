import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.shield.indicators import canonical_indicator
from app.backend.knowledge.indicators import _INDICATORS
from app.agents.chat.schemas import ChatAnswer


class AnalyzeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2000)


class LookupInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1, max_length=250)


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=3, max_length=300)


class ChatTools:
    def __init__(
        self,
        store,
        ai_service,
        client,
        *,
        user_messages,
        sources=(),
        web_enabled=True,
        has_image=False,
    ):
        self.store, self.ai_service, self.client = store, ai_service, client
        self.user_messages = user_messages
        self.web_enabled = web_enabled
        self.has_image = has_image
        self.require_source = False
        self.web_requested = False
        self.web_error = None
        self.sources = {source["id"]: source for source in sources}
        self.allowed_keys = {source["key"] for source in sources if source.get("key")}
        self.allowed_keys.update(
            key for source in sources for key in source.get("indicator_keys", [])
        )
        self.search_entry_points = []
        self.steps = []

    @staticmethod
    def definitions():
        return [
            {"name": name, "description": description, "parameters": schema.model_json_schema()}
            for name, description, schema in (
                (
                    "analyze_message",
                    "Phân tích nguyên văn tin khách gửi bằng Lá chắn; không xác minh danh tính người gửi",
                    AnalyzeInput,
                ),
                (
                    "lookup_indicator",
                    "Tra chỉ báo đã trích từ tin; chỉ trả số tin báo và trạng thái xác minh, không đọc hồ sơ người khác",
                    LookupInput,
                ),
                (
                    "search_public_web",
                    "Tìm nguồn công khai về thương hiệu/chương trình/tên miền; không gửi dữ liệu cá nhân",
                    SearchInput,
                ),
            )
        ]

    def source(self, kind, title, **fields):
        source = {
            "id": uuid4().hex,
            "kind": kind,
            "title": title,
            "checked_at": datetime.now(timezone.utc).isoformat(),
            **fields,
        }
        self.sources[source["id"]] = source
        return source

    async def call(self, name, arguments):
        handlers = {
            "analyze_message": (AnalyzeInput, self.analyze),
            "lookup_indicator": (LookupInput, self.lookup),
            "search_public_web": (SearchInput, self.search),
        }
        if name not in handlers:
            return {"ok": False, "error": "Công cụ không được phép"}
        schema, handler = handlers[name]
        try:
            params = schema.model_validate(arguments)
            result = await asyncio.wait_for(handler(params), timeout=35)
            self.steps.append(
                {
                    "tool": name,
                    "ok": result.get("available", True),
                    **({"error_code": result["error_code"]} if result.get("error_code") else {}),
                }
            )
            return {"ok": True, **result}
        except (ValidationError, ValueError):
            return {
                "ok": False,
                "error": "Tham số phải đúng schema và xuất phát từ tin nhắn khách gửi",
            }
        except Exception:
            self.steps.append({"tool": name, "ok": False})
            return {
                "ok": False,
                "error": "Không truy xuất được nguồn này. Nêu rõ chưa xác minh, không tự tạo kết quả.",
            }

    async def analyze(self, params):
        if not any(params.text in message for message in self.user_messages):
            raise ValueError("Message outside conversation")
        result = await self.ai_service.analyze_report(params.text)
        keys = [canonical_indicator(item) for item in result.indicators]
        self.allowed_keys.update(keys)
        source = self.source(
            "analysis",
            "Phân tích tin nhắn bạn cung cấp",
            verification_status="unverified",
            indicator_keys=keys,
        )
        return {
            "source": source,
            "verdict": result.verdict,
            "reasons": result.reasons,
            "advice": result.advice,
            "indicators": keys,
            "limitations": "Đây là phân tích nội dung, chưa xác thực người gửi hoặc độ an toàn của đường link.",
        }

    async def lookup(self, params):
        if params.key not in self.allowed_keys:
            raise ValueError("Extract the indicator first")
        aliases = [params.key]
        if params.key.startswith("account:"):
            aliases.append("number:" + params.key.rsplit(":", 1)[-1])
        rows = self.store.q(
            f"SELECT indicator,n_reports,status,last_seen,scope FROM "
            f"(SELECT *, CASE WHEN indicator LIKE 'account:%' THEN 'exact' ELSE 'unscoped' END AS scope "
            f"FROM ({_INDICATORS}) i) x WHERE indicator = ANY(?)",
            aliases,
        )
        records = [
            {
                "n_reports": row["n_reports"],
                "status": row["status"],
                "scope": "exact" if row["indicator"] == params.key else "bank_unknown",
                "last_seen": row["last_seen"],
            }
            for row in rows
        ]
        source = self.source(
            "knowledge",
            "Đối chiếu kho chỉ báo",
            key=params.key,
            records=records,
            verification_status="unverified",
        )
        return {
            "source": source,
            "records": records,
            "matched": bool(records),
            "limitations": "Không có tin báo không chứng minh an toàn. rejected/expired không phải chỉ báo đang hiệu lực; nhiều tin báo chưa phải đã xác minh.",
        }

    async def search(self, params):
        from .web import safe_search_query, safe_source_url

        self.web_requested = True
        if self.web_error:
            return self.web_error
        if not self.web_enabled or not callable(getattr(self.client, "search_public_web", None)):
            self.web_error = {
                "available": False,
                "sources": [],
                "error_code": "search_disabled",
                "limitations": "Tra cứu Internet chưa được bật hoặc model không hỗ trợ.",
            }
            return self.web_error
        try:
            result = await self.client.search_public_web(safe_search_query(params.query))
        except Exception as error:
            quota = getattr(error, "code", None) == 429
            self.web_error = {
                "available": False,
                "sources": [],
                "error_code": "quota_exceeded" if quota else "search_unavailable",
                "limitations": "Tra cứu nguồn công khai đang tạm giới hạn lượt sử dụng; chưa thể xác minh qua Internet."
                if quota
                else "Chưa truy cập được nguồn công khai để kiểm chứng thông báo.",
            }
            return self.web_error
        sources = [
            self.source("web", str(item.get("title") or "Nguồn công khai")[:200], url=item["url"])
            for item in result.get("sources", [])[:8]
            if safe_source_url(item.get("url", ""))
        ]
        if sources and result.get("search_entry_point"):
            self.search_entry_points.append(result["search_entry_point"][:30000])
        return {
            "available": True,
            "sources": sources,
            "summary": result.get("summary", "")[:6000]
            if sources
            else "Không nhận được nguồn web có thể dẫn chứng.",
            "limitations": "Nguồn web xác minh nội dung công khai; không xác thực người gửi tin nhắn hoặc đích liên kết trên thiết bị khách.",
        }

    def finish(self, answer: ChatAnswer, *, allow_uncited=False):
        if any(key not in self.sources for key in answer.source_ids):
            raise ValueError(
                "source_ids chưa tồn tại. Gọi tool lấy nguồn và dùng chính source.id/sources[].id; không tự đặt tên nguồn."
            )
        if answer.status != "not_enough_information" and not answer.source_ids:
            raise ValueError(
                "Muốn đánh giá suspicious/no_obvious_signs, hãy gọi analyze_message hoặc tool tra cứu để lấy source.id. Nếu chỉ hướng dẫn chung chưa kiểm tra tin nhắn, dùng status=not_enough_information và source_ids=[]."
            )
        if self.require_source and not answer.source_ids and not allow_uncited:
            raise ValueError(
                "Đã có kết quả tool cho tin nhắn cụ thể. Hãy dẫn source_ids từ server_tool_results, kể cả khi kết luận chưa xác minh được. Các ID có thể dùng: "
                + ", ".join(self.sources)
            )
        sources = [self.sources[key] for key in dict.fromkeys(answer.source_ids)]
        limitations = list(answer.limitations)
        if self.web_requested and not any(source["kind"] == "web" for source in sources):
            answer = answer.model_copy(
                update={
                    "status": "not_enough_information",
                    "message": "Tôi chưa có nguồn Internet được dẫn chứng để xác minh thông báo này. Phân tích nội dung chưa đủ để kết luận chương trình hoặc người gửi là thật hay giả.",
                    "reasons": ["Chưa hoàn tất đối chiếu nguồn công khai."],
                    "next_steps": [
                        "Tự mở ứng dụng hoặc website chính thức bằng địa chỉ bạn đã biết để kiểm tra thông báo.",
                        "Liên hệ kênh hỗ trợ trong ứng dụng chính thức; giữ bí mật OTP, PIN và mật khẩu trong khi chờ đối chiếu.",
                    ],
                    "follow_up": None,
                }
            )
            limitations = [self.web_error["limitations"]] if self.web_error else []
            limitations.append(
                "Câu trả lời này chưa có nguồn Internet để xác minh chương trình hoặc thương hiệu."
            )
        return {
            **answer.model_dump(),
            "limitations": list(dict.fromkeys(limitations)),
            "sources": sources,
            "search_entry_points": self.search_entry_points,
            "steps": self.steps,
            "mode": "gemini",
        }

    def fallback(self, reason):
        return self.finish(
            ChatAnswer(
                status="not_enough_information",
                message=reason,
                next_steps=["Không cung cấp PIN/OTP; đối chiếu qua ứng dụng hoặc kênh chính thức."],
                limitations=["Lượt hỏi này chưa hoàn tất kiểm chứng."],
            ),
            allow_uncited=True,
        )
