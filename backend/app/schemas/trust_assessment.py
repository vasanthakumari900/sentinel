"""Pydantic response schemas for Phase C evidence-based trust assessments."""
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


TrustEvidenceStatus = Literal[
    "VERIFIED",
    "FAILED",
    "INCONCLUSIVE",
    "NOT_AVAILABLE",
    "NOT_APPLICABLE",
]


class TrustEvidenceItemResponse(BaseModel):
    evidence_id: str
    category: str
    evidence_source: str
    verification_method: str
    verification_status: TrustEvidenceStatus
    verification_timestamp: str
    independent_verification: bool
    cryptographic_verification: bool
    reliability_classification: str
    applicable_document_type: str
    evidence_reference: Optional[str] = None
    reason: str
    limitations: List[str] = Field(default_factory=list)
    policy_version: str


class TrustAssessmentResponse(BaseModel):
    id: str
    case_id: str
    document_id: Optional[str] = None
    version_number: int
    trust_score: Optional[float] = None
    score_interpretation: str
    evidence_completeness: float
    verification_coverage: float
    confidence_indicator: str
    authenticity_verified: bool = False
    category_scores: Dict[str, Any] = Field(default_factory=dict)
    evidence_items: List[Dict[str, Any]] = Field(default_factory=list)
    coverage_summary: Dict[str, Any] = Field(default_factory=dict)
    limitations: List[str] = Field(default_factory=list)
    policy_version: str
    engine_version: str
    source_screening_run_id: Optional[str] = None
    source_decision_id: Optional[str] = None
    previous_assessment_id: Optional[str] = None
    created_by: Optional[str] = None
    assessment_timestamp: datetime

    @field_validator("category_scores", "coverage_summary", mode="before")
    @classmethod
    def _coerce_dict(cls, value: Any) -> Dict[str, Any]:
        return value if isinstance(value, dict) else {}

    @field_validator("evidence_items", "limitations", mode="before")
    @classmethod
    def _coerce_list(cls, value: Any) -> List[Any]:
        return value if isinstance(value, list) else []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class TrustAssessmentEvidenceResponse(BaseModel):
    case_id: str
    assessment_id: str
    policy_version: str
    engine_version: str
    coverage_summary: Dict[str, Any] = Field(default_factory=dict)
    evidence_items: List[Dict[str, Any]] = Field(default_factory=list)
