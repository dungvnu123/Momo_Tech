"""Result contract for an isolated hypothesis check; normal investigations keep their schema."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .schemas import AppID, Evidence, Text

Role = Literal["suspected_participant", "possible_victim", "no_adverse_evidence", "undetermined"]


class ApplicationComparison(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app_id: AppID
    before_role: Role = "undetermined"
    after_role: Role = "undetermined"
    reason: Text
    evidence: list[Evidence] = Field(default_factory=list, max_length=10)
    verification_status: Literal["unverified"] = "unverified"


class WhatIfExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["deepseek", "rule"]
    status: Literal["completed"] = "completed"
    summary: Text
    what_if: dict
    base_version_id: str | None = None
    as_of: str
    independent_evidence: list[Evidence] = Field(default_factory=list, max_length=30)
    application_comparisons: list[ApplicationComparison] = Field(default_factory=list, max_length=100)
    missing_information: list[Text] = Field(default_factory=list, max_length=30)
    assessment_coverage: dict | None = None
    tool_steps: list[dict] = Field(default_factory=list)
    model_turns: int = 0
    fallback_reason: str | None = None
