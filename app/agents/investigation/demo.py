from app.services.tool_llm import ModelTurn, ToolCall
from .context import visible_reads


class DemoInvestigationClient:
    def ensure_ready(self):
        pass

    async def complete(self, messages, tools):
        responses = visible_reads(messages)
        app_id = messages[1].content.split("app_id=", 1)[1].splitlines()[0].removesuffix(".")
        if "ASSESSMENT_V2" in messages[0].content:
            if not responses:
                return ModelTurn(tool_calls=[ToolCall(id="demo-scope", name="cluster_money_flow", arguments={"app_ids": [app_id]})])
            return ModelTurn(tool_calls=[ToolCall(id="demo-finish", name="submit_case", arguments={
                "verdict": "inconclusive", "confidence": 0,
                "benign_explanation": "Demo chỉ kiểm tra đường đi dữ liệu, không đánh giá gian lận.",
                "missing_information": ["Chưa chạy suy luận LLM thật."],
                "cluster_assessment": {"level": "insufficient_data", "reason": "Bản demo không đưa ra nhận định rủi ro.",
                    "evidence": [{"claim": "Đã đọc tổng hợp phạm vi demo.", "source": "demo-scope"}],
                    "limitations": ["Luồng demo cố định, không dùng để đánh giá gian lận."]},
            })])
        stage = len(responses)
        name, arguments = "get_application", {"app_id": app_id}
        if stage:
            latest = responses[-1]
            if not latest["ok"]:
                stage = 4
        if stage == 1:
            name, arguments = "money_flow", {"app_id": app_id, "limit": 5}
        elif stage == 2:
            application = responses[0]["data"]["application"]
            name, arguments = "neighbors", {
                "node_id": application.get("device_node_id", "app:" + app_id),
                "edge_type": "USES_DEVICE", "direction": "incoming", "limit": 5,
            }
        elif stage == 3:
            edges = responses[-1]["data"]["edges"]
            if edges:
                name, arguments = "get_evidence", {"edge_id": edges[0]["edge_id"]}
            else:
                stage = 4
        if stage >= 4:
            successful = [response for response in responses if response["ok"]]
            name, arguments = "submit_case", {
                "verdict": "inconclusive", "confidence": 0,
                "benign_explanation": "Bản demo chỉ kiểm tra luồng đọc dữ liệu, chưa đánh giá gian lận.",
                "evidence": [{"claim": "Đã truy xuất dữ liệu qua tool trong bản demo.",
                              "source": successful[-1]["tool_call_id"]}] if successful else [],
            }
        return ModelTurn(tool_calls=[ToolCall(id=f"demo-{len(responses) + 1}", name=name, arguments=arguments)])
