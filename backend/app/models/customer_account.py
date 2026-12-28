"""Dedicated customer account model for public self-service registration."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, String
from app.database.base import Base


class CustomerAccountStatus:
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"


class CustomerAccount(Base):
    """Stores public customer account state, separated from privileged staff RBAC.

    Links 1:1 to a non-privileged principal in `users` (`role='CUSTOMER'`) so all
    existing foreign keys (cases, documents, audit logs, login challenges, revoked
    tokens) remain intact with zero destructive schema changes.
    """

    __tablename__ = "customer_accounts"
    __table_args__ = (
        CheckConstraint(
            "account_status IN ('PENDING_VERIFICATION','ACTIVE','SUSPENDED')",
            name="ck_customer_accounts_status",
        ),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    full_name = Column(String(100), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    email_verified = Column(Boolean, nullable=False, default=False)
    account_status = Column(
        String(24),
        nullable=False,
        default=CustomerAccountStatus.PENDING_VERIFICATION,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), index=True)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    last_login_at = Column(DateTime(timezone=True), nullable=True)
