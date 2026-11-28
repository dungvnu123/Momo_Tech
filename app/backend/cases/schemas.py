from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version_id: str = Field(min_length=1, max_length=64)
    expected_revision: int = Field(ge=0)
    outcome: Literal["confirmed", "rejected", "needs_information"]
    reason: str = Field(min_length=10, max_length=1500)
    evidence_refs: list[str] = Field(default_factory=list, max_length=20)
    share_with_agent: bool = False

    @field_validator("reason")
    @classmethod
    def trim_reason(cls, value):
        value = value.strip()
        if len(value) < 10:
            raise ValueError("State the basis for verification")
        return value

    @model_validator(mode="after")
    def require_evidence(self):
        if self.outcome != "needs_information" and not self.evidence_refs:
            raise ValueError("Confirmation/rejection requires source record IDs")
        if any(not ref or len(ref) > 150 for ref in self.evidence_refs):
            raise ValueError("Invalid evidence reference")
        return self
