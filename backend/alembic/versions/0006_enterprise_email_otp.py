"""Add login_challenges table for two-factor email OTP authentication.

Revision ID: 0006_enterprise_email_otp
Revises: 0005_phase_d_immutability_and_pages
Create Date: 2026-12-27

Additive cross-dialect migration:
- Creates `login_challenges` table storing hashed pre-auth challenge tokens
  and keyed HMAC-SHA256 OTP verifiers (never plaintext OTP values).
- Does not alter or delete existing user records or audit history.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_enterprise_email_otp"
down_revision: Union[str, None] = "0005_phase_d_immutability_and_pages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "login_challenges",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("challenge_token_hash", sa.String(length=64), nullable=False),
        sa.Column("otp_verifier", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("mfa_attempt_count", sa.Integer(), nullable=False),
        sa.Column("resend_count", sa.Integer(), nullable=False),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("email_otp_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("client_ip", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING','MFA_PENDING','COMPLETED','EXPIRED','LOCKED','INVALIDATED','DELIVERY_FAILED')",
            name="ck_login_challenges_status",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="ck_login_challenges_attempts_nonneg"),
        sa.CheckConstraint("max_attempts >= 1", name="ck_login_challenges_max_attempts_pos"),
        sa.CheckConstraint("mfa_attempt_count >= 0", name="ck_login_challenges_mfa_attempts_nonneg"),
        sa.CheckConstraint("resend_count >= 0", name="ck_login_challenges_resend_nonneg"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_login_challenges_user_id", "login_challenges", ["user_id"], unique=False)
    op.create_index(
        "ix_login_challenges_challenge_token_hash",
        "login_challenges",
        ["challenge_token_hash"],
        unique=True,
    )
    op.create_index("ix_login_challenges_status", "login_challenges", ["status"], unique=False)
    op.create_index("ix_login_challenges_expires_at", "login_challenges", ["expires_at"], unique=False)
    op.create_index("ix_login_challenges_created_at", "login_challenges", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_login_challenges_created_at", table_name="login_challenges")
    op.drop_index("ix_login_challenges_expires_at", table_name="login_challenges")
    op.drop_index("ix_login_challenges_status", table_name="login_challenges")
    op.drop_index("ix_login_challenges_challenge_token_hash", table_name="login_challenges")
    op.drop_index("ix_login_challenges_user_id", table_name="login_challenges")
    op.drop_table("login_challenges")
