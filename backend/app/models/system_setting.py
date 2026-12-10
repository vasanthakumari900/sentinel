from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String
from app.database.base import Base


class SystemSetting(Base):
    """Stores operator-configured forensic thresholds and retention policies."""

    __tablename__ = "system_settings"

    key = Column(String(50), primary_key=True, default="default")
    face_similarity_threshold = Column(Float, nullable=False, default=0.60)
    ela_anomaly_threshold = Column(Float, nullable=False, default=18.0)
    noise_anomaly_threshold = Column(Float, nullable=False, default=22.0)
    preferred_ocr_engine = Column(String(40), nullable=False, default="AUTO_SELECT")
    blockchain_rpc_url = Column(String(255), nullable=True, default="")
    evidence_retention_days = Column(Integer, nullable=False, default=90)
    report_retention_days = Column(Integer, nullable=False, default=30)
    auto_purge_enabled = Column(Boolean, nullable=False, default=True)
    updated_by = Column(String(36), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
