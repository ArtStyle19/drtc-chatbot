"""Votes on the answers (spec 006): codes and numbers only, never text.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _one_of(column: str, values: tuple[str, ...], *, nullable: bool = False) -> str:
    listed = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({listed})" + (f" OR {column} IS NULL" if nullable else "")


def upgrade() -> None:
    op.create_table(
        "consultation_feedback",
        sa.Column("receipt_id", sa.Uuid(), primary_key=True),
        sa.Column("rating", sa.String(8), nullable=False),
        sa.Column("reason", sa.String(32), nullable=True),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("abstention_reason", sa.String(32), nullable=True),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("prompt_version", sa.String(64), nullable=False),
        sa.Column("claims_shown", sa.SmallInteger(), nullable=False),
        sa.Column("claims_dropped", sa.SmallInteger(), nullable=False),
        sa.Column("follow_up", sa.Boolean(), nullable=False),
        sa.Column("understanding", sa.String(16), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("voted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(_one_of("rating", ("up", "down")), name="rating"),
        sa.CheckConstraint(
            _one_of(
                "reason",
                (
                    "citation_wrong",
                    "incomplete",
                    "not_answered",
                    "abstained_wrongly",
                    "misunderstood",
                    "other",
                ),
                nullable=True,
            ),
            name="reason",
        ),
        sa.CheckConstraint(_one_of("outcome", ("answer", "partial", "abstention")), name="outcome"),
        sa.CheckConstraint(
            _one_of(
                "abstention_reason",
                (
                    "out_of_scope",
                    "insufficient_evidence",
                    "unsupported_claims",
                    "search_degraded",
                    "provider_failed",
                ),
                nullable=True,
            ),
            name="abstention_reason",
        ),
        sa.CheckConstraint(
            _one_of("understanding", ("original", "reformulated", "corrected", "combined")),
            name="understanding",
        ),
        sa.CheckConstraint("claims_shown >= 0 AND claims_dropped >= 0", name="claims"),
    )
    op.create_index("ix_consultation_feedback_voted_at", "consultation_feedback", ["voted_at"])


def downgrade() -> None:
    op.drop_index("ix_consultation_feedback_voted_at", table_name="consultation_feedback")
    op.drop_table("consultation_feedback")
