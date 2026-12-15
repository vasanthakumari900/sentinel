from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

RiskLevel = Literal[
    "LOW_RISK",
    "INCONCLUSIVE",
    "REQUIRES_REVIEW",
    "SUSPICIOUS",
    "HIGH_FRAUD_RISK",
]


class RiskOverrideRequest(BaseModel):
    requested_risk_level: RiskLevel
    reason: str = Field(min_length=10, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _require_meaningful_reason(cls, value: str) -> str:
        normalized = value.strip()
        if sum(character.isalnum() for character in normalized) < 10:
            raise ValueError("Provide a meaningful reason of at least 10 alphanumeric characters.")
        return normalized

    model_config = ConfigDict(extra="forbid")


class RiskOverrideDecision(BaseModel):
    decision_reason: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("decision_reason")
    @classmethod
    def _normalize_decision_reason(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None

    model_config = ConfigDict(extra="forbid")


class RiskOverrideResponse(BaseModel):
    id: str
    case_id: str
    original_risk_level: str
    requested_risk_level: str
    reason: str
    requested_by: str
    requested_at: datetime
    status: str
    approved_by: Optional[str] = None
    rejected_by: Optional[str] = None
    decided_at: Optional[datetime] = None
    decision_reason: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
