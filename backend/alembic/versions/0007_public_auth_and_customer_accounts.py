"""Add customer_accounts and password_reset_tokens tables for public authentication.

Revision ID: 0007_public_auth_and_customer_accounts
Revises: 0006_enterprise_email_otp
Create Date: 2026-12-28

Additive cross-dialect migration:
- Creates `customer_accounts` for public self-service customer identity state.
- Creates `password_reset_tokens` storing keyed HMAC verifiers only (never plaintext).
- Preserves all existing users, cases, documents, reports, audit logs, and evidence.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_public_auth_and_customer_accounts"
down_revision: Union[str, None] = "0006_enterprise_email_otp"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customer_accounts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("account_status", sa.String(length=24), nullable=False, server_default=sa.text("'PENDING_VERIFICATION'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "account_status IN ('PENDING_VERIFICATION','ACTIVE','SUSPENDED')",
            name="ck_customer_accounts_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_customer_accounts_user_id", "customer_accounts", ["user_id"], unique=True)
    op.create_index("ix_customer_accounts_email", "customer_accounts", ["email"], unique=True)
    op.create_index("ix_customer_accounts_account_status", "customer_accounts", ["account_status"], unique=False)
    op.create_index("ix_customer_accounts_created_at", "customer_accounts", ["created_at"], unique=False)

    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'PENDING'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("client_ip", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING','USED','EXPIRED','INVALIDATED','DELIVERY_FAILED')",
            name="ck_password_reset_tokens_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"], unique=False)
    op.create_index("ix_password_reset_tokens_token_hash", "password_reset_tokens", ["token_hash"], unique=True)
    op.create_index("ix_password_reset_tokens_status", "password_reset_tokens", ["status"], unique=False)
    op.create_index("ix_password_reset_tokens_expires_at", "password_reset_tokens", ["expires_at"], unique=False)
    op.create_index("ix_password_reset_tokens_created_at", "password_reset_tokens", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_password_reset_tokens_created_at", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_expires_at", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_status", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_token_hash", table_name="password_reset_tokens")
    op.drop_index("ix_password_reset_tokens_user_id", table_name="password_reset_tokens")
    op.drop_table("password_reset_tokens")

    op.drop_index("ix_customer_accounts_created_at", table_name="customer_accounts")
    op.drop_index("ix_customer_accounts_account_status", table_name="customer_accounts")
    op.drop_index("ix_customer_accounts_email", table_name="customer_accounts")
    op.drop_index("ix_customer_accounts_user_id", table_name="customer_accounts")
    op.drop_table("customer_accounts")
