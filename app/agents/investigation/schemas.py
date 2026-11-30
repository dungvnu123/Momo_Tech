from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .prompt_resources import MESSAGES

AppID = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class InvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    app_id: AppID
    cluster_id: AppID | None = None
    conversation_id: str | None = None
    stream_response: bool = Field(default=False, alias="streamResponse")


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim: Text
    source: str = Field(min_length=1, max_length=128, description=MESSAGES["evidence_source_description"])
    record_ids: list[Annotated[str, StringConstraints(min_length=1, max_length=256)]] = Field(default_factory=list, max_length=20,
        description=MESSAGES["evidence_records_description"])


class ClusterAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: Literal["suspicious", "no_pattern_observed", "insufficient_data"]
    reason: Text
    evidence: list[Evidence] = Field(min_length=1, max_length=10)
    limitations: list[Text] = Field(default_factory=list, max_length=10)
    verification_status: Literal["unverified"] = "unverified"


class ApplicationAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app_id: AppID
    role: Literal["suspected_participant", "possible_victim", "no_adverse_evidence", "undetermined"]
    reason: Text
    evidence: list[Evidence] = Field(default_factory=list, max_length=10)
    missing_information: list[Text] = Field(default_factory=list, max_length=10)
    assessment_status: Literal["assessed", "not_assessed"] = "assessed"
    verification_status: Literal["unverified"] = "unverified"

    @model_validator(mode="after")
    def grounded_role(self):
        if self.assessment_status == "assessed" and not self.evidence:
            raise ValueError(MESSAGES["assessed_needs_evidence"])
        if self.assessment_status == "not_assessed" and self.role != "undetermined":
            raise ValueError(MESSAGES["unassessed_role_undetermined"])
        if self.role == "undetermined" and not self.missing_information:
            raise ValueError(MESSAGES["application_information_missing"])
        return self


class TransactionAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transfer_id: AppID
    recommendation: Literal["allow", "warn", "hold", "review"] = Field(
        description=MESSAGES["transaction_recommendation_description"])
    reason: Text
    evidence: list[Evidence] = Field(min_length=1, max_length=10)


class CaseSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: Literal["fraud_ring", "victims", "benign", "inconclusive"]
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False,
                             description=MESSAGES["verdict_confidence_description"])
    summary: Text | None = None
    cluster_assessment: ClusterAssessment | None = None
    application_assessments: list[ApplicationAssessment] = Field(default_factory=list, max_length=100)
    missing_information: list[Text] = Field(default_factory=list, max_length=10)
    transaction_assessments: list[TransactionAssessment] = Field(default_factory=list, max_length=50)
    members: list[AppID] = Field(default_factory=list, max_length=100,
                                description=MESSAGES["members_description"])
    victims: list[AppID] = Field(default_factory=list, max_length=100,
                                description=MESSAGES["victims_description"])
    evidence: list[Evidence] = Field(default_factory=list, max_length=30)
    benign_explanation: Text = Field(description=MESSAGES["benign_explanation_description"])
    actions: list[Text] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_case(self):
        if set(self.members) & set(self.victims):
            raise ValueError(MESSAGES["members_victims_disjoint"])
        if self.verdict == "fraud_ring" and not self.members:
            raise ValueError(MESSAGES["fraud_requires_members"])
        if self.verdict == "victims" and not self.victims:
            raise ValueError(MESSAGES["victims_requires_victims"])
        if self.verdict != "fraud_ring" and self.members:
            raise ValueError(MESSAGES["members_only_fraud"])
        if self.verdict not in {"fraud_ring", "victims"} and self.victims:
            raise ValueError(MESSAGES["victims_only_fraud_or_victims"])
        if self.verdict != "inconclusive" and not self.evidence:
            raise ValueError(MESSAGES["definitive_requires_evidence"])
        return self


class ToolStep(BaseModel):
    tool_call_id: str
    name: str
    result: dict


class InvestigationResult(BaseModel):
    run_id: str
    app_id: str
    conversation_id: str | None = None
    status: Literal["completed", "limit_reached", "failed"]
    reason: str | None = None
    case: CaseSubmission
    steps: list[ToolStep]
    model_turns: int = Field(default=0, ge=0)
    assessment_coverage: dict | None = None


def submit_definition() -> dict:
    return {"name": "submit_case", "description": MESSAGES["submit_case_description"],
            "parameters": CaseSubmission.model_json_schema()}
