from sqlalchemy import Column, DateTime, Integer, String

from app.database.base import Base


class AuditLegacyAnchor(Base):
    __tablename__ = "audit_legacy_anchors"

    anchor_key = Column(String(64), primary_key=True)
    anchor_version = Column(Integer, nullable=False)
    record_count = Column(Integer, nullable=False)
    snapshot_fingerprint_sha256 = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False)
    anchored_at = Column(DateTime(timezone=True), nullable=False)
    chained_prefix_count = Column(Integer, nullable=False)
    chained_prefix_fingerprint_sha256 = Column(String(64), nullable=False)
    attribution_snapshot_fingerprint_sha256 = Column(String(64), nullable=True)
    audit_event_id = Column(String(36), unique=True, nullable=True)
