"""Tables of the consultation context (spec 006). There is exactly one, and it holds NO text.

``consultation_feedback``: one vote per result, keyed by the id of the receipt the server signed with that
result. Every column is a code from a closed list or a number: what was asked or answered is never stored
(constitution VI). The CHECK constraints make the database refuse anything else, whatever the code does.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Index, SmallInteger, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from drtc_chatbot.shared_kernel.infrastructure.persistence import Base

RATINGS = ("up", "down")
REASONS = (
    "citation_wrong",
    "incomplete",
    "not_answered",
    "abstained_wrongly",
    "misunderstood",
    "other",
)
OUTCOMES = ("answer", "partial", "abstention")
ABSTENTION_REASONS = (
    "out_of_scope",
    "insufficient_evidence",
    "unsupported_claims",
    "search_degraded",
    "provider_failed",
)
UNDERSTANDINGS = ("original", "reformulated", "corrected", "combined")


def _one_of(column: str, values: tuple[str, ...], *, nullable: bool = False) -> str:
    listed = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({listed})" + (f" OR {column} IS NULL" if nullable else "")


class FeedbackRow(Base):
    __tablename__ = "consultation_feedback"
    __table_args__ = (
        CheckConstraint(_one_of("rating", RATINGS), name="rating"),
        CheckConstraint(_one_of("reason", REASONS, nullable=True), name="reason"),
        CheckConstraint(_one_of("outcome", OUTCOMES), name="outcome"),
        CheckConstraint(
            _one_of("abstention_reason", ABSTENTION_REASONS, nullable=True),
            name="abstention_reason",
        ),
        CheckConstraint(_one_of("understanding", UNDERSTANDINGS), name="understanding"),
        CheckConstraint("claims_shown >= 0 AND claims_dropped >= 0", name="claims"),
        Index("ix_consultation_feedback_voted_at", "voted_at"),
    )

    receipt_id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True)
    rating: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str | None] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(16))
    abstention_reason: Mapped[str | None] = mapped_column(String(32))
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(64))
    claims_shown: Mapped[int] = mapped_column(SmallInteger())
    claims_dropped: Mapped[int] = mapped_column(SmallInteger())
    follow_up: Mapped[bool] = mapped_column(Boolean())
    understanding: Mapped[str] = mapped_column(String(16))
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    voted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
