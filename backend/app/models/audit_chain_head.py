from sqlalchemy import Column, DateTime, Integer, String
from sqlalchemy.sql import func

from app.database.base import Base


class AuditChainHead(Base):
    __tablename__ = "audit_chain_heads"

    chain_name = Column(String(50), primary_key=True)
    last_sequence = Column(Integer, nullable=False, default=0)
    last_hash = Column(String(64), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
