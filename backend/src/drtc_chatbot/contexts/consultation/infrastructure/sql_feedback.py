"""FeedbackStore adapter over PostgreSQL (spec 006): one row per receipt, codes and numbers only."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from drtc_chatbot.contexts.consultation.domain.conversation import UnderstandingMode
from drtc_chatbot.contexts.consultation.domain.feedback import (
    RECEIPT_LIFETIME,
    FeedbackReason,
    Rating,
    ReceiptData,
    ResultKind,
    Vote,
)
from drtc_chatbot.contexts.consultation.infrastructure.models import FeedbackRow


class SqlFeedbackStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def upsert(self, vote: Vote) -> None:
        receipt = vote.receipt
        values = {
            "receipt_id": uuid.UUID(hex=receipt.id),
            "rating": vote.rating.value,
            "reason": vote.reason.value if vote.reason else None,
            "outcome": receipt.outcome.value,
            "abstention_reason": receipt.abstention_reason,
            "provider": receipt.provider,
            "model": receipt.model,
            "prompt_version": receipt.prompt_version,
            "claims_shown": receipt.claims_shown,
            "claims_dropped": receipt.claims_dropped,
            "follow_up": receipt.follow_up,
            "understanding": receipt.understanding.value,
            "answered_at": receipt.issued_at,
            "voted_at": vote.voted_at,
            "updated_at": vote.voted_at,
        }
        statement = insert(FeedbackRow).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[FeedbackRow.receipt_id],
            set_={
                "rating": statement.excluded.rating,
                "reason": statement.excluded.reason,
                "updated_at": statement.excluded.updated_at,
            },
        )
        async with self._sessions() as session, session.begin():
            await session.execute(statement)

    async def votes(self, *, since: datetime | None = None) -> Sequence[Vote]:
        query = select(FeedbackRow).order_by(FeedbackRow.voted_at)
        if since is not None:
            query = query.where(FeedbackRow.voted_at >= since)
        async with self._sessions() as session:
            rows = (await session.execute(query)).scalars().all()
        return [_vote(row) for row in rows]


def _vote(row: FeedbackRow) -> Vote:
    receipt = ReceiptData(
        id=row.receipt_id.hex,
        issued_at=row.answered_at,
        expires_at=row.answered_at + RECEIPT_LIFETIME,
        outcome=ResultKind(row.outcome),
        abstention_reason=row.abstention_reason,
        provider=row.provider,
        model=row.model,
        prompt_version=row.prompt_version,
        claims_shown=row.claims_shown,
        claims_dropped=row.claims_dropped,
        follow_up=row.follow_up,
        understanding=UnderstandingMode(row.understanding),
    )
    return Vote(
        receipt,
        Rating(row.rating),
        FeedbackReason(row.reason) if row.reason else None,
        row.updated_at,
    )
