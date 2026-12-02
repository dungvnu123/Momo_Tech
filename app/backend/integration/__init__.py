from datetime import datetime
from zoneinfo import ZoneInfo

from .reports import analyze_report
from .transfers import check_transfer
from .investigation import investigate
from .whatif import explain_what_if


class BackendAI:
    def __init__(self, service, client, store):
        self.service, self.client, self.store = service, client, store
        self.last_success_at = None   # lần model trả kết quả hợp lệ gần nhất (có key ≠ provider đang chạy được)

    def _mark(self, result):
        if result.get("mode") == "deepseek" and result.get("status", "completed") == "completed":
            self.last_success_at = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(timespec="seconds")
        return result

    def ready(self):
        try:
            self.client.ensure_ready()
            return True
        except Exception:
            return False

    async def analyze_report(self, text):
        return self._mark(await analyze_report(self, text))

    async def check_transfer(self, ctx):
        return self._mark(await check_transfer(self, ctx))

    async def investigate(self, alert):
        async for event in investigate(self, alert):
            if event.get("type") == "case":
                self._mark(event["case"])
            yield event

    async def explain_what_if(self, alert, whatif, base_case=None, base_version_id=None):
        async for event in explain_what_if(self, alert, whatif, base_case, base_version_id):
            if event.get("type") == "case":
                self._mark(event["case"])
            yield event


__all__ = ["BackendAI"]
