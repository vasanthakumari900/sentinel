"""Pre-authentication email OTP login challenge model (zero plaintext OTP storage)."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, String
from app.database.base import Base


class LoginChallengeStatus:
    PENDING = "PENDING"
    MFA_PENDING = "MFA_PENDING"
    COMPLETED = "COMPLETED"
    EXPIRED = "EXPIRED"
    LOCKED = "LOCKED"
    INVALIDATED = "INVALIDATED"
    DELIVERY_FAILED = "DELIVERY_FAILED"


class LoginChallenge(Base):
    """Short-lived, single-use pre-authentication challenge bound to one user.

    Stores only the SHA-256 hash of the opaque challenge token and a keyed
    HMAC-SHA256 verifier of the six-digit email OTP (cleared once verified,
    expired, locked, or invalidated). Never stores plaintext OTP values.
    """

    __tablename__ = "login_challenges"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING','MFA_PENDING','COMPLETED','EXPIRED','LOCKED','INVALIDATED','DELIVERY_FAILED')",
            name="ck_login_challenges_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_login_challenges_attempts_nonneg"),
        CheckConstraint("max_attempts >= 1", name="ck_login_challenges_max_attempts_pos"),
        CheckConstraint("mfa_attempt_count >= 0", name="ck_login_challenges_mfa_attempts_nonneg"),
        CheckConstraint("resend_count >= 0", name="ck_login_challenges_resend_nonneg"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    challenge_token_hash = Column(String(64), unique=True, index=True, nullable=False)
    otp_verifier = Column(String(64), nullable=True)
    status = Column(String(30), nullable=False, default=LoginChallengeStatus.PENDING, index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=5)
    mfa_attempt_count = Column(Integer, nullable=False, default=0)
    resend_count = Column(Integer, nullable=False, default=0)
    last_sent_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    email_otp_verified_at = Column(DateTime(timezone=True), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    client_ip = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
