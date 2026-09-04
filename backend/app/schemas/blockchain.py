from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict


class BlockchainRecordResponse(BaseModel):
    id: str
    document_id: str
    document_hash: str
    case_reference: str
    tx_hash: Optional[str] = None
    block_number: Optional[int] = None
    network: str
    verification_result: str
    integrity_status: str
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


class IntegrityVerifyRequest(BaseModel):
    sha256_hash: str


class IntegrityVerifyResponse(BaseModel):
    sha256_hash: str
    status: str
    record: Optional[BlockchainRecordResponse] = None
    message: str
