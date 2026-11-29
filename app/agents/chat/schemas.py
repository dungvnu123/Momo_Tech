from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["suspicious", "not_enough_information", "no_obvious_signs"]
    message: str = Field(min_length=1, max_length=4000)
    reasons: list[str] = Field(default_factory=list, max_length=6)
    next_steps: list[str] = Field(default_factory=list, max_length=6)
    limitations: list[str] = Field(default_factory=list, max_length=5)
    source_ids: list[str] = Field(default_factory=list, max_length=12)
    follow_up: str | None = Field(default=None, max_length=500)


class ChatPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: Literal["greeting", "guidance", "analyze_message", "verify_public_info", "follow_up"]
    excerpt: str = Field(default="", max_length=2000)
    public_query: str = Field(default="", max_length=300)
