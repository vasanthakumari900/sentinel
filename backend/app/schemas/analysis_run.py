import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator


class AnalysisRunResponse(BaseModel):
    id: str
    case_id: str
    run_number: int
    trigger: str
    created_at: datetime
    created_by: Optional[str] = None
    evidence_fingerprint: Optional[str] = None
    evidence_fingerprint_version: int = 1
    evidence_manifest_json: List[Dict[str, str]] = Field(default_factory=list)
    evidence_count: int = 0
    document_ids_json: List[str] = Field(default_factory=list)
    consent_version: int = 0
    candidate_risk_level: str = Field(validation_alias=AliasChoices("risk_level", "candidate_risk_level"))
    candidate_trust_score: Optional[float] = Field(
        default=None,
        validation_alias=AliasChoices("trust_score", "candidate_trust_score"),
    )
    effective_risk_level: Optional[str] = None
    effective_trust_score: Optional[float] = None
    assurance_level: Optional[str] = None
    sufficiency_state: Optional[str] = None
    summary: Optional[str] = None
    supersedes_run_id: Optional[str] = None
    downgrade_blocked: bool = False
    blocked_reason: Optional[str] = None
    contains_biometric_reference: bool = False
    biometric_scrub_state: str = "NONE"

    @field_validator("document_ids_json", "evidence_manifest_json", mode="before")
    @classmethod
    def _coerce_json_list(cls, value: Any) -> List[Any]:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                return []
        return value if isinstance(value, list) else []

    model_config = ConfigDict(from_attributes=True)
