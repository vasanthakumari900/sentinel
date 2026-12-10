from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, String
from app.database.base import Base


class RevokedToken(Base):
    """Persists revoked JWT IDs (jti) until natural token expiry."""

    __tablename__ = "revoked_tokens"

    jti = Column(String(64), primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_type = Column(String(20), default="access", nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
