import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Text
from app.database.base import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), nullable=True, index=True)
    user_name = Column(String(100), nullable=True)
    user_role = Column(String(50), nullable=True)
    action = Column(String(100), nullable=False, index=True)  # LOGIN, LOGOUT, CREATE_CASE, UPLOAD_DOCUMENT, RUN_ANALYSIS, VERIFY_DOCUMENT, EXPORT_REPORT
    resource = Column(String(100), nullable=True)  # case_id, doc_id, user_id
    status = Column(String(30), default="SUCCESS")  # SUCCESS, FAILURE, DENIED
    ip_address = Column(String(50), nullable=True)
    details = Column(Text, nullable=True)
    timestamp = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
