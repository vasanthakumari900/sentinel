"""Harden case_decisions for Phase B.1 human adjudication and dual-control safeguards.

Revision ID: 0003_phase_b1_decision_hardening
Revises: 0002_phase_b_case_decisions
Create Date: 2026-12-26

Additive columns plus `ck_case_decisions_type` CHECK constraint update to allow
`HUMAN_ADJUDICATION`; preserves all existing decision rows.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_phase_b1_decision_hardening"
down_revision: Union[str, None] = "0002_phase_b_case_decisions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("case_decisions", sa.Column("evidence_refs", sa.JSON(), nullable=True))
    op.add_column(
        "case_decisions",
        sa.Column("human_generated", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "case_decisions",
        sa.Column("is_cryptographic_verification", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "case_decisions",
        sa.Column("requires_second_review", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "case_decisions",
        sa.Column("approval_status", sa.String(length=30), server_default="NOT_REQUIRED", nullable=False),
    )
    op.add_column("case_decisions", sa.Column("second_reviewer_id", sa.String(length=36), nullable=True))
    op.add_column("case_decisions", sa.Column("second_reviewer_name", sa.String(length=120), nullable=True))
    op.add_column("case_decisions", sa.Column("second_reviewer_role", sa.String(length=40), nullable=True))

    with op.batch_alter_table("case_decisions") as batch_op:
        batch_op.drop_constraint("ck_case_decisions_type", type_="check")
        batch_op.create_check_constraint(
            "ck_case_decisions_type",
            "decision_type IN ('AUTOMATED', 'HUMAN_REVIEW', 'HUMAN_ADJUDICATION', 'HUMAN_OVERRIDE')",
        )


def downgrade() -> None:
    with op.batch_alter_table("case_decisions") as batch_op:
        batch_op.drop_constraint("ck_case_decisions_type", type_="check")
        batch_op.create_check_constraint(
            "ck_case_decisions_type",
            "decision_type IN ('AUTOMATED', 'HUMAN_REVIEW', 'HUMAN_OVERRIDE')",
        )
    op.drop_column("case_decisions", "second_reviewer_role")
    op.drop_column("case_decisions", "second_reviewer_name")
    op.drop_column("case_decisions", "second_reviewer_id")
    op.drop_column("case_decisions", "approval_status")
    op.drop_column("case_decisions", "requires_second_review")
    op.drop_column("case_decisions", "is_cryptographic_verification")
    op.drop_column("case_decisions", "human_generated")
    op.drop_column("case_decisions", "evidence_refs")
