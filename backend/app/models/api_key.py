import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
)
from sqlalchemy.orm import relationship
from app.database.base import Base


class ApiKey(Base):
    """Scoped external integration API key. Stores keyed HMAC-SHA256 hash only — never plaintext."""

    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE','REVOKED')", name="ck_api_keys_status"),
        CheckConstraint(
            "rate_limit_per_minute >= 1 AND rate_limit_per_minute <= 600",
            name="ck_api_keys_rate_limit",
        ),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    owner_user_id = Column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(100), nullable=False)
    key_prefix = Column(String(24), nullable=False, unique=True, index=True)
    key_hash = Column(String(64), nullable=False, unique=True, index=True)
    scopes = Column(JSON, nullable=False, default=list)
    status = Column(String(16), nullable=False, default="ACTIVE", index=True)
    rate_limit_per_minute = Column(Integer, nullable=False, default=60)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    last_used_at = Column(DateTime(timezone=True), nullable=True)
    last_used_ip = Column(String(64), nullable=True)
    usage_count = Column(Integer, nullable=False, default=0)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by = Column(String(36), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )

    owner = relationship("User")
