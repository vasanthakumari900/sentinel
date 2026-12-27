"""Pydantic schemas for the Phase B + B.1 explainable decision framework."""
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


DecisionOutcome = Literal["PASS", "REVIEW", "FAIL"]
DecisionType = Literal["AUTOMATED", "HUMAN_REVIEW", "HUMAN_ADJUDICATION", "HUMAN_OVERRIDE"]
EvidenceState = Literal[
    "VERIFIED",
    "FAILED",
    "INCONCLUSIVE",
    "NOT_AVAILABLE",
    "NOT_APPLICABLE",
]


class DecisionEvidenceItem(BaseModel):
    evidence_id: str
    category: str
    method: str
    result: EvidenceState
    severity: str
    reliability: str
    source_document: Optional[str] = None
    source_service: str
    timestamp: str
    verification_details: str
    related_rule_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    reason_code: str


class DecisionRuleResult(BaseModel):
    rule_id: str
    priority: int
    category: str
    description: str
    outcome: Literal["TRIGGERED", "SATISFIED", "NOT_TRIGGERED", "NOT_APPLICABLE"]
    effect: Literal["FAIL", "REVIEW", "PASS", "INFO"]
    evidence_ids: List[str] = Field(default_factory=list)
    reason_code: str
    explanation: str


class MandatoryReviewReason(BaseModel):
    rule_id: str
    reason_code: str
    message: str


class CaseDecisionResponse(BaseModel):
    id: str
    case_id: str
    version_number: int
    decision_type: str
    decision: DecisionOutcome
    previous_decision: Optional[DecisionOutcome] = None
    decision_code: str
    decision_reason: str
    confidence_level: str
    policy_version: str
    evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    positive_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    negative_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    missing_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    conflicting_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    mandatory_review_reasons: List[Dict[str, Any]] = Field(default_factory=list)
    rule_results: List[Dict[str, Any]] = Field(default_factory=list)
    evidence_items: List[Dict[str, Any]] = Field(default_factory=list)
    evidence_refs: List[str] = Field(default_factory=list)
    analysis_run_id: Optional[str] = None
    trust_score_snapshot: Optional[float] = None
    risk_level_snapshot: Optional[str] = None
    human_generated: bool = False
    is_cryptographic_verification: bool = False
    requires_second_review: bool = False
    approval_status: str = "NOT_REQUIRED"
    decided_by: Optional[str] = None
    decided_by_name: Optional[str] = None
    decided_by_role: Optional[str] = None
    second_reviewer_id: Optional[str] = None
    second_reviewer_name: Optional[str] = None
    second_reviewer_role: Optional[str] = None
    review_comment: Optional[str] = None
    override_reason: Optional[str] = None
    supersedes_decision_id: Optional[str] = None
    pending_adjudication: Optional[Dict[str, Any]] = None
    decision_timestamp: datetime

    @field_validator("evidence_summary", mode="before")
    @classmethod
    def _coerce_dict(cls, value: Any) -> Dict[str, Any]:
        return value if isinstance(value, dict) else {}

    @field_validator(
        "positive_evidence",
        "negative_evidence",
        "missing_evidence",
        "conflicting_evidence",
        "mandatory_review_reasons",
        "rule_results",
        "evidence_items",
        "evidence_refs",
        mode="before",
    )
    @classmethod
    def _coerce_list(cls, value: Any) -> List[Any]:
        return value if isinstance(value, list) else []

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class CaseDecisionEvidenceResponse(BaseModel):
    case_id: str
    decision_id: str
    decision: DecisionOutcome
    policy_version: str
    evidence_summary: Dict[str, Any] = Field(default_factory=dict)
    positive_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    negative_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    missing_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    conflicting_evidence: List[Dict[str, Any]] = Field(default_factory=list)
    evidence_items: List[Dict[str, Any]] = Field(default_factory=list)


class CaseDecisionRulesResponse(BaseModel):
    case_id: str
    decision_id: str
    decision: DecisionOutcome
    policy_version: str
    mandatory_review_reasons: List[Dict[str, Any]] = Field(default_factory=list)
    rule_results: List[Dict[str, Any]] = Field(default_factory=list)


class HumanReviewRequest(BaseModel):
    comment: str = Field(..., min_length=5, max_length=1000)


class HumanAdjudicationRequest(BaseModel):
    decision: DecisionOutcome
    reason: str = Field(..., min_length=10, max_length=1000)
    evidence_refs: List[str] = Field(default_factory=list, max_length=25)
    comment: Optional[str] = Field(default=None, max_length=1000)


class AdjudicationConfirmRequest(BaseModel):
    approved: bool
    comment: str = Field(..., min_length=5, max_length=1000)


class DecisionOverrideRequest(BaseModel):
    new_decision: DecisionOutcome
    reason: str = Field(..., min_length=10, max_length=1000)
    evidence_refs: List[str] = Field(default_factory=list, max_length=25)
    comment: Optional[str] = Field(default=None, max_length=1000)
