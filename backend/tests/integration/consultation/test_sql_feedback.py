"""Votes in PostgreSQL (spec 006): one per result, replaced on a second vote, and NO text anywhere."""

from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from tests.unit.consultation.test_feedback import NOW, data

from drtc_chatbot.contexts.consultation.domain.feedback import (
    FeedbackReason,
    Rating,
    ResultKind,
    Vote,
)
from drtc_chatbot.contexts.consultation.infrastructure.sql_feedback import SqlFeedbackStore

pytestmark = pytest.mark.docker


@pytest.mark.spec("006-FR-016")
async def test_a_second_vote_on_the_same_result_replaces_the_first(db_sessions) -> None:  # type: ignore[no-untyped-def]
    store = SqlFeedbackStore(db_sessions)
    receipt = data()

    await store.upsert(Vote.create(receipt, Rating.UP, None, NOW))
    await store.upsert(
        Vote.create(receipt, Rating.DOWN, FeedbackReason.INCOMPLETE, NOW + timedelta(minutes=5))
    )
    await store.upsert(Vote.create(replace(receipt, id="0" * 32), Rating.UP, None, NOW))

    votes = await store.votes()
    assert len(votes) == 2
    first = next(v for v in votes if v.receipt.id == receipt.id)
    assert (first.rating, first.reason) == (Rating.DOWN, FeedbackReason.INCOMPLETE)
    assert first.receipt == receipt  # the technical facts come back exactly
    assert await store.votes(since=NOW + timedelta(hours=1)) == []


@pytest.mark.spec("006-FR-014")
@pytest.mark.spec("006-SC-005")
async def test_the_table_has_no_column_that_could_hold_text(db_sessions) -> None:  # type: ignore[no-untyped-def]
    async with db_sessions() as session:
        columns = (
            await session.execute(
                text(
                    "SELECT column_name, data_type, character_maximum_length FROM information_schema.columns "
                    "WHERE table_name = 'consultation_feedback'"
                )
            )
        ).all()

    assert {c.data_type for c in columns} <= {
        "uuid", "character varying", "smallint", "boolean", "timestamp with time zone",
    }  # fmt: skip
    assert all((c.character_maximum_length or 0) <= 64 for c in columns)


@pytest.mark.spec("006-FR-014")
async def test_the_database_refuses_a_reason_or_outcome_outside_the_closed_lists(
    db_sessions,
) -> None:  # type: ignore[no-untyped-def]
    store = SqlFeedbackStore(db_sessions)
    await store.upsert(Vote.create(data(outcome=ResultKind.ABSTENTION), Rating.UP, None, NOW))

    async with db_sessions() as session:
        with pytest.raises(IntegrityError):
            async with session.begin():
                await session.execute(
                    text("UPDATE consultation_feedback SET reason = 'mi DNI es 45678912'")
                )
