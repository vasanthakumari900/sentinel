import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from app.database.base import Base


class ReportArtifact(Base):
    """Tracks encrypted generated dossier PDFs and their retention/deletion lifecycle."""

    __tablename__ = "report_artifacts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    case_id = Column(String(50), ForeignKey("cases.case_id", ondelete="CASCADE"), nullable=False, index=True)
    filename = Column(String(255), nullable=False)
    file_path = Column(String(500), nullable=True)
    sha256_hash = Column(String(64), nullable=True)
    file_size = Column(Integer, default=0, nullable=False)
    encryption_key_id = Column(String(32), default="k1", nullable=True)
    created_by = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    is_deleted = Column(Boolean, default=False, nullable=False, index=True)
    deleted_at = Column(DateTime(timezone=True), nullable=True)
    deleted_by = Column(String(36), nullable=True)
    deletion_reason = Column(String(255), nullable=True)

    case = relationship("ScreeningCase", back_populates="reports")
