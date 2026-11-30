import json
from app.services.tool_llm import ModelTurn, ToolCall
from app.agents.investigation.context import visible_reads


class RealtimeClient:
    def __init__(self, *, skip=False):
        self.calls, self.skip = ([], skip)

    def ensure_ready(self):
        pass

    async def complete(self, messages, definitions):
        reads = visible_reads(messages)
        names = {d["name"] for d in definitions}
        if "triage" in names:
            payload = json.loads(next((m.content for m in messages if m.role == "user")))
            name, args = (
                "triage",
                {
                    "decisions": [
                        {
                            "cluster_id": c["cluster_id"],
                            "decision": "skip" if self.skip else "investigate",
                            "reason": "Review source-linked new activity",
                        }
                        for c in payload["clusters"]
                    ]
                },
            )
        else:
            scope = next((read for read in reads if read["tool"] in {"read_case_snapshot", "cluster_money_flow"}), None)
            if scope is None:
                name = "read_case_snapshot" if "read_case_snapshot" in names else "cluster_money_flow"
                self.calls.append(name)
                return ModelTurn(tool_calls=[ToolCall(id=f"live-call-{len(self.calls)}", name=name, arguments={})])
            focused = scope["data"].get("triggering_transfer_id")
            transaction_source = next((read for read in reads if focused and (
                read["data"].get("transfer", {}).get("transfer_id") == focused
                or any(row["transfer_id"] == focused for row in read["data"].get("transfers", []))
            )), None)
            if focused and transaction_source is None:
                self.calls.append("get_transfer")
                return ModelTurn(tool_calls=[ToolCall(id=f"live-call-{len(self.calls)}", name="get_transfer", arguments={"transfer_id": focused})])
            proof = {
                "claim": "The scoped records require verification",
                "source": scope["tool_call_id"],
            }
            args = {
                "verdict": "inconclusive",
                "confidence": 0.4,
                "members": [],
                "victims": [],
                "summary": "New transfer activity needs human verification",
                "evidence": [proof],
                "benign_explanation": "An ordinary payment remains possible",
                "missing_information": ["Ask the customer"],
                "actions": ["Verify recipient and customer intent"],
                "cluster_assessment": {
                    "level": "suspicious",
                    "reason": "New source-linked activity",
                    "evidence": [proof],
                    "limitations": ["Reports and roles remain unverified"],
                },
                "application_assessments": [
                    {
                        "app_id": a["app_id"],
                        "role": "undetermined",
                        "reason": "Observed loan snapshot",
                        "evidence": [{**proof, "record_ids": [a["record_id"]]}],
                        "missing_information": ["Verify intent"],
                    }
                    for a in scope["data"]["application_summaries"]
                ],
            }
            if focused:
                args["transaction_assessments"] = [
                    {
                        "transfer_id": focused,
                        "recommendation": "review",
                        "reason": "Check actual transfer state",
                        "evidence": [
                            {
                                "claim": "Exact triggering transaction",
                                "source": transaction_source["tool_call_id"],
                            }
                        ],
                    }
                ]
            name = "submit_case"
        self.calls.append(name)
        return ModelTurn(
            tool_calls=[ToolCall(id=f"live-call-{len(self.calls)}", name=name, arguments=args)]
        )
