from typing import Annotated, Literal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

from app.utils import load_prompt_catalog

Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
EdgeType = Literal[
    "HAS_WALLET", "APPLIED_BY", "USES_DEVICE", "REFERENCE", "FROM_IP", "SIM_IN",
    "SENT_TO", "OPENED_ON", "REPORTED_BY",
    "MENTIONS", "RESOLVED_AS", "HOUSEHOLD_CANDIDATE",
    "HAS_LOAN", "TRANSFER_ATTEMPT",
]


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ApplicationInput(ToolInput):
    app_id: Identifier


class PageInput(ToolInput):
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=100000)


class NeighborsInput(PageInput):
    node_id: Identifier
    edge_type: EdgeType | None = None
    direction: Literal["both", "incoming", "outgoing"] = "both"


class MoneyFlowInput(PageInput):
    app_id: Identifier


class EvidenceInput(ToolInput):
    edge_id: Identifier


class NodeInput(PageInput):
    node_id: Identifier


class ClusterInput(ToolInput):
    cluster_id: Identifier


class ClusterMoneyInput(PageInput):
    cluster_id: Identifier | None = None
    app_ids: list[Identifier] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def scope(self):
        if bool(self.cluster_id) == bool(self.app_ids) or len(set(self.app_ids)) != len(self.app_ids):
            raise ValueError("Supply cluster_id or distinct app_ids, exclusively")
        return self


class ApplicationsInput(ToolInput):
    app_ids: list[Identifier] = Field(min_length=1, max_length=50)


class ToolError(BaseModel):
    code: str
    message: str


class ToolResponse(BaseModel):
    ok: bool
    tool: str
    data: dict[str, JsonValue] | None = None
    error: ToolError | None = None


INPUTS = {
    "cluster_money_flow": ClusterMoneyInput,
    "get_application": ApplicationInput,
    "neighbors": NeighborsInput,
    "money_flow": MoneyFlowInput,
    "get_evidence": EvidenceInput,
    "get_cluster": ClusterInput,
    "account_senders": NodeInput,
    "reports_mentioning": NodeInput,
    "timeline": ApplicationsInput,
    "tech_profile": ApplicationsInput,
    "entity_info": NodeInput,
}
DESCRIPTIONS = load_prompt_catalog(Path(__file__).with_name("prompts") / "tool_descriptions.json")
