import json
from pathlib import Path
from app.agents.investigation import InvestigationAgent
from app.types.schemas import AgentContext
from app.backend import mock_ai
from app.backend.agent_tools import BackendAgentTools


async def investigate(self, alert):
    if not self.ready():
        for event in mock_ai.investigate(alert, self.store, alert["ts"]):
            yield event
        return
    tools = BackendAgentTools(self.store, alert)
    if not tools.ids:
        yield {
            "type": "case",
            "case": {
                "verdict": "inconclusive",
                "confidence": 0,
                "members": [],
                "victims": [],
                "evidence": [],
                "actions": [],
                "mode": "deepseek",
                "status": "failed",
                "reason": "snapshot_empty",
                "missing_information": ["Không có hồ sơ hợp lệ tại thời điểm cảnh báo."],
            },
        }
        return
    agent = InvestigationAgent(self.client, tools_factory=lambda: tools, require_assessments=True, max_assessment_passes=3,
                               operation_timeout=90, timeout_seconds=420)   # chạy nền: kết luận cả cụm cần > 30 giây/lượt
    agent.prompt_file = Path(__file__).resolve().parents[1] / "investigation_prompt.md"
    context = AgentContext(metadata={"cluster_id": alert["cluster_id"]})
    async for event, data in agent._events(tools.ids[0], context):
        if event == "coverage_progress":
            yield {"type": "step", "tool": None, "thought": f"Đánh giá hồ sơ lượt {data['pass']}",
                   "result": f"Đã đánh giá {data['assessed']}/{data['scope_size']}; lượt này: {', '.join(data['focus_app_ids'])}"}
        elif event == "model_step":
            yield {
                "type": "step",
                "tool": None,
                "thought": "Đang chọn bước kiểm tra tiếp theo.",
                "result": ", ".join(data["requested_tools"]),
            }
        elif event == "tool_result":
            yield {
                "type": "step",
                "tool": data["name"],
                "thought": "Đối chiếu dữ liệu tại thời điểm cảnh báo.",
                "result": json.dumps(data["result"], ensure_ascii=False),
            }
        elif event == "done":
            case = {
                **data["case"],
                "evidence": [
                    e["claim"] + " [" + e["source"] + "]" for e in data["case"]["evidence"]
                ],
                "cluster_id": alert["cluster_id"],
                "as_of": alert["ts"],
                "mode": "deepseek",
                "run_id": data["run_id"],
                "status": data["status"],
                "reason": data["reason"],
            }
            case["source_evidence"] = data["case"]["evidence"]
            case["tool_steps"] = data["steps"]
            case["model_turns"] = data["model_turns"]
            case["assessment_coverage"] = data.get("assessment_coverage")
            if data["status"] == "completed" and (getattr(self, "guard", None) is None or self.guard()):
                from app.backend.cases.repository import persist_case

                # ponytail: kiểm tra quyền rồi mới ghi, chưa cùng 1 transaction với finish — cửa sổ rất hẹp; gộp nếu chạy nhiều worker thật
                persist_case(self.store, alert, case)
            yield {"type": "case", "case": case}
