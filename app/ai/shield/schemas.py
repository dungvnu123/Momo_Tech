from typing import Literal

from pydantic import Field, field_validator, model_validator

from ..common.schemas import Confidence, Contract, Reason


class Indicator(Contract):
    kind: Literal["bank_account", "wallet", "phone", "url"]
    raw: str = Field(min_length=1, max_length=250)
    bank: str | None = Field(default=None, max_length=30)


class UnresolvedReceiver(Contract):
    kind: Literal["bank_account", "wallet", "receiver"]
    raw: str = Field(min_length=1, max_length=80)
    number: str = Field(pattern=r"^[0-9]{6,20}$")

class ReportRequest(Contract):
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Report cannot be blank")
        return value

class ReportAnalysis(Contract):
    verdict: Literal["scam", "suspicious", "safe"]
    confidence: Confidence
    tactics: list[str] = Field(default_factory=list, max_length=10)
    indicators: list[Indicator] = Field(default_factory=list, max_length=30)
    unresolved_receivers: list[UnresolvedReceiver] = Field(default_factory=list)
    reporter_is_victim: bool
    reasons: list[Reason] = Field(min_length=1, max_length=5)
    advice: Reason

    @model_validator(mode="after")
    def coherent_victim_verdict(self):
        # Lời kể của nạn nhân không bao giờ hiển thị "an toàn". Model hay chấm bản thân lời kể là safe nhưng đánh dấu
        # nạn nhân đúng (đo 03/12: B3-013 hỏng 3/4 lần vì bị từ chối) → nâng lên suspicious thay vì làm hỏng cả lượt.
        if self.reporter_is_victim and self.verdict == "safe":
            self.verdict = "suspicious"
        return self
