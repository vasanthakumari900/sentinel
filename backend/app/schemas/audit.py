from datetime import datetime
from typing import Dict, Optional
from pydantic import BaseModel, ConfigDict


class AuditLogCreate(BaseModel):
    user_id: Optional[str] = None
    user_name: Optional[str] = None
    user_role: Optional[str] = None
    action: str
    resource: Optional[str] = None
    status: str = "SUCCESS"
    ip_address: Optional[str] = None
    details: Optional[str] = None


class AuditLogResponse(AuditLogCreate):
    id: str
    sequence_num: Optional[int] = None
    prev_hash: Optional[str] = None
    entry_hash: Optional[str] = None
    timestamp: datetime
    canonical_version: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


class LegacyAuditHistoryVerification(BaseModel):
    status: str
    record_count: int
    cryptographically_verified: bool


class AuditChainVerificationResponse(BaseModel):
    valid: bool
    checked_entries: int
    cryptographically_verified_entries: int
    chain_status: str
    prev_hash_continuity: Optional[str] = None
    hmac_verification: Optional[str] = None
    failure_classification: Optional[str] = None
    missing_historical_key_possible: bool = False
    broken_sequence: Optional[int] = None
    unverified_hmac_range: Optional[Dict[str, int]] = None
    legacy_history: LegacyAuditHistoryVerification
    message: str
