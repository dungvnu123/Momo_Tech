from app.backend import mock_ai
from app.backend.knowledge.reports import report_view

RULES = "luật (chưa cấu hình AI)"


def fallback_report(text, *, mode):
    result = mock_ai.analyze_report(text)
    # Rules can raise a warning. A matching template or isolated keyword cannot establish safety or fraud.
    if result["verdict"] == "safe" or (result["verdict"] == "suspicious" and result["confidence"] <= 0.5):
        result.update(
            verdict="inconclusive",
            assessment_status="inconclusive",
            confidence=None,
            reasons=["Luật dự phòng chưa đủ căn cứ để kết luận về tin nhắn này."],
            advice="Trước khi làm theo, hãy xác minh qua kênh chính thức. Nếu đã chuyển tiền hoặc thấy giao dịch lạ, "
                   "hãy giữ biên lai và liên hệ ngay ngân hàng hoặc ví để yêu cầu tra soát.",
        )
    return {**result, "mode": mode}


async def analyze_report(self, text):
    if not self.ready():
        return fallback_report(text, mode=RULES)
    result = await self.service.analyze_report(text)
    return report_view(result)
