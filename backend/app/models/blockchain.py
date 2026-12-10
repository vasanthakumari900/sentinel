import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Integer, String
from app.database.base import Base


class BlockchainRecord(Base):
    __tablename__ = "blockchain_records"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    block_index = Column(Integer, nullable=True, index=True)
    document_id = Column(String(36), nullable=False, index=True)
    document_hash = Column(String(64), nullable=False, index=True)
    case_reference = Column(String(50), nullable=False, index=True)
    prev_hash = Column(String(64), nullable=True)
    record_hash = Column(String(64), nullable=True, index=True)
    tx_hash = Column(String(100), nullable=True)
    block_number = Column(Integer, nullable=True)
    network = Column(String(50), default="SENTINEL_INTERNAL_CRYPTO_LEDGER")
    verification_result = Column(String(50), default="RECORDED")
    integrity_status = Column(String(50), default="VALID")
    timestamp = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
