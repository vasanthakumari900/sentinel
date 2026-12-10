from datetime import datetime
import re
from typing import Optional
from pydantic import BaseModel, ConfigDict, field_validator


class BlockchainRecordResponse(BaseModel):
    id: str
    block_index: Optional[int] = None
    document_id: str
    document_hash: str
    case_reference: str
    prev_hash: Optional[str] = None
    record_hash: Optional[str] = None
    tx_hash: Optional[str] = None
    block_number: Optional[int] = None
    network: str
    verification_result: str
    integrity_status: str
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


class IntegrityVerifyRequest(BaseModel):
    sha256_hash: str

    @field_validator("sha256_hash")
    @classmethod
    def validate_sha256(cls, v: str) -> str:
        clean = v.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", clean):
            raise ValueError("sha256_hash must be a valid 64-character hexadecimal SHA-256 digest.")
        return clean


class IntegrityVerifyResponse(BaseModel):
    sha256_hash: str
    status: str
    record: Optional[BlockchainRecordResponse] = None
    message: str
