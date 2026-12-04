"""Recording votes and the satisfaction report (spec 006, US2): use cases, route and command, no database."""

import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

import httpx
import pytest
from typer.testing import CliRunner

from drtc_chatbot.bootstrap.container import ConsultationModule
from drtc_chatbot.contexts.consultation.application.record_feedback import (
    FeedbackRate,
    FeedbackReport,
    RecordFeedback,
)
from drtc_chatbot.contexts.consultation.domain.errors import (
    FeedbackInvalidError,
    FeedbackRateLimitedError,
    ReceiptExpiredError,
    ReceiptInvalidError,
)
from drtc_chatbot.contexts.consultation.domain.feedback import (
    RECEIPT_LIFETIME,
    FeedbackReason,
    Rating,
    ResultKind,
    Vote,
)
from drtc_chatbot.contexts.consultation.presentation.cli.app import build_app
from drtc_chatbot.entrypoints.http.app import create_app
from tests.conftest import make_settings
from tests.unit.consultation.fakes import ACTOR, RECEIPTS, SpyGenerator, SpyRetriever, Ticker, build
from tests.unit.consultation.test_ask_question import honest_draft
from tests.unit.consultation.test_consult_cli import Module
from tests.unit.consultation.test_feedback import NOW, data


class MemoryStore:
    def __init__(self) -> None:
        self.rows: dict[str, Vote] = {}

    async def upsert(self, vote: Vote) -> None:
        self.rows[vote.receipt.id] = vote

    async def votes(self, *, since: datetime | None = None) -> Sequence[Vote]:
        return [v for v in self.rows.values() if since is None or v.voted_at >= since]


def recorder(store: MemoryStore, *, per_minute: int = 20, now: datetime = NOW) -> RecordFeedback:
    return RecordFeedback(
        store, RECEIPTS, FeedbackRate(per_minute, monotonic=Ticker()), now=lambda: now
    )


@pytest.mark.spec("006-FR-016")
async def test_a_vote_is_recorded_once_per_result_and_can_be_changed() -> None:
    store = MemoryStore()
    receipt = RECEIPTS.issue(data())

    await recorder(store).execute(ACTOR, receipt, Rating.UP, None)
    changed = await recorder(store).execute(
        ACTOR, receipt, Rating.DOWN, FeedbackReason.MISUNDERSTOOD
    )

    assert len(store.rows) == 1
    assert changed.rating is Rating.DOWN and changed.changeable_until == NOW + RECEIPT_LIFETIME


@pytest.mark.spec("006-FR-015")
async def test_an_altered_or_expired_receipt_and_a_wrong_reason_are_refused_without_spending_the_rate() -> (
    None
):
    store = MemoryStore()
    record = recorder(store, per_minute=1)
    receipt = RECEIPTS.issue(data())

    with pytest.raises(ReceiptInvalidError):
        await record.execute(ACTOR, receipt[:-2] + "AA", Rating.UP, None)
    with pytest.raises(FeedbackInvalidError):
        await record.execute(ACTOR, receipt, Rating.DOWN, FeedbackReason.ABSTAINED_WRONGLY)
    with pytest.raises(ReceiptExpiredError):
        await recorder(store, now=NOW + timedelta(days=2)).execute(ACTOR, receipt, Rating.UP, None)
    await record.execute(
        ACTOR, receipt, Rating.UP, None
    )  # the one vote of this minute is still there

    with pytest.raises(FeedbackRateLimitedError):
        await record.execute(ACTOR, receipt, Rating.UP, None)
    assert len(store.rows) == 1


@pytest.mark.spec("006-FR-018")
async def test_the_report_groups_satisfaction_by_outcome_model_and_kind_of_question() -> None:
    store = MemoryStore()
    record = recorder(store)
    votes = [
        (data(id="a" * 32), Rating.UP, None),
        (data(id="b" * 32), Rating.DOWN, FeedbackReason.MISUNDERSTOOD),
        (
            data(
                id="c" * 32,
                outcome=ResultKind.ABSTENTION,
                abstention_reason="out_of_scope",
                follow_up=False,
            ),
            Rating.DOWN,
            FeedbackReason.ABSTAINED_WRONGLY,
        ),
        (data(id="d" * 32, follow_up=False, model="otro"), Rating.UP, None),
    ]
    for receipt, rating, reason in votes:
        await record.execute(ACTOR, RECEIPTS.issue(receipt), rating, reason)

    summary = await FeedbackReport(store).execute()

    assert (summary.total.votes, summary.total.satisfaction) == (4, 0.5)
    assert summary.total.reasons == {"abstained_wrongly": 1, "misunderstood": 1}
    assert summary.by_outcome["abstention:out_of_scope"].satisfaction == 0.0
    assert set(summary.by_model) == {"gemini/gemini-3.5-flash-lite", "gemini/otro"}
    assert summary.by_follow_up["seguimiento (reformulated)"].votes == 2
    assert summary.by_follow_up["primera pregunta"].votes == 2


# ------------------------------------------------------------------------------------------------- the route
@asynccontextmanager
async def client_with(
    store: MemoryStore, *, per_minute: int = 20
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(make_settings())
    app.state.consultation = ConsultationModule(
        ask_question=build(SpyRetriever(), SpyGenerator(draft=honest_draft())),
        record_feedback=RecordFeedback(
            store, RECEIPTS, FeedbackRate(per_minute, monotonic=Ticker()), now=lambda: NOW
        ),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as client:
        yield client
    await app.state.container.aclose()


URL = "/api/v1/consultations/feedback"


@pytest.mark.spec("006-FR-013")
async def test_the_receipt_of_an_answer_is_voted_through_the_api() -> None:
    store = MemoryStore()
    async with client_with(store) as client:
        answer = (
            await client.post("/api/v1/consultations", json={"question": "¿Cuándo se cancela?"})
        ).json()
        receipt = answer["feedback"]["receipt"]
        up = await client.post(URL, json={"receipt": receipt, "rating": "up"})
        down = await client.post(
            URL, json={"receipt": receipt, "rating": "down", "reason": "incomplete"}
        )

    assert up.status_code == 200, up.text
    assert down.json()["rating"] == "down" and down.json()["reason"] == "incomplete"
    assert down.json()["changeable_until"]
    assert len(store.rows) == 1


@pytest.mark.spec("006-FR-015")
@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"receipt": "nada.nada", "rating": "up"}, "receipt_invalid"),
        ({"receipt": "VALID", "rating": "down"}, "feedback_invalid"),
        ({"receipt": "VALID", "rating": "up", "reason": "other"}, "feedback_invalid"),
    ],
)
async def test_a_bad_vote_is_a_422_with_its_code(body: dict[str, str], code: str) -> None:
    receipt = RECEIPTS.issue(data())
    async with client_with(MemoryStore()) as client:
        response = await client.post(
            URL, json={**body, "receipt": body["receipt"].replace("VALID", receipt)}
        )

    assert response.status_code == 422
    assert response.json()["code"] == code


async def test_too_many_votes_are_a_429_with_retry_after() -> None:
    receipt = RECEIPTS.issue(data())
    async with client_with(MemoryStore(), per_minute=1) as client:
        await client.post(URL, json={"receipt": receipt, "rating": "up"})
        response = await client.post(URL, json={"receipt": receipt, "rating": "up"})

    assert response.status_code == 429
    assert response.json()["code"] == "feedback_rate_limited"
    assert int(response.headers["Retry-After"]) >= 1


async def test_without_votes_configured_the_route_says_so() -> None:
    app = create_app(make_settings())
    app.state.consultation = ConsultationModule(ask_question=build(SpyRetriever(), None))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as client:
        response = await client.post(URL, json={"receipt": "a.b", "rating": "up"})
    await app.state.container.aclose()

    assert response.status_code == 503


# ------------------------------------------------------------------------------------------------ the command
class ReportModule(Module):
    def __init__(self, store: MemoryStore) -> None:
        super().__init__()
        self.feedback_report = FeedbackReport(store)


@pytest.mark.spec("006-SC-006")
def test_the_report_command_prints_satisfaction_and_reasons_and_never_text() -> None:
    store = MemoryStore()

    async def vote() -> None:
        await recorder(store).execute(ACTOR, RECEIPTS.issue(data()), Rating.UP, None)
        await recorder(store).execute(
            ACTOR, RECEIPTS.issue(data(id="e" * 32)), Rating.DOWN, FeedbackReason.CITATION_WRONG
        )

    asyncio.run(vote())  # the command runs its own event loop: this test must not be inside one

    @asynccontextmanager
    async def factory() -> AsyncIterator[ReportModule]:
        yield ReportModule(store)

    result = CliRunner().invoke(build_app(factory), ["feedback-report"])  # type: ignore[arg-type]
    empty = CliRunner().invoke(build_app(_empty_factory), ["feedback-report"])  # type: ignore[arg-type]

    assert result.exit_code == 0, result.output
    assert "Votos: 2 · satisfacción (👍 / total) 50 %" in result.output
    assert "citation_wrong 1" in result.output
    assert "Todavía no hay votos." in empty.output


@asynccontextmanager
async def _empty_factory() -> AsyncIterator[ReportModule]:
    yield ReportModule(MemoryStore())
