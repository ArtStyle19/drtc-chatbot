"""A follow-up question: rewritten to stand on its own, checked, then the flow of spec 005 (spec 006, US1)."""

import asyncio

import pytest

from drtc_chatbot.contexts.consultation.application.ask_question import AskSettings
from drtc_chatbot.contexts.consultation.application.dto import (
    TERMINAL_EVENTS,
    AbstentionEvent,
    AnswerEvent,
    Stage,
    StageEvent,
    UnderstandingEvent,
)
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.contexts.consultation.domain.answer import (
    Citation,
    Claim,
    ClaimKind,
    DraftAnswer,
    Outcome,
)
from drtc_chatbot.contexts.consultation.domain.conversation import (
    UnderstandingCause,
    UnderstandingMode,
)
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
    HistoryInvalidError,
    RateLimitedError,
)
from drtc_chatbot.contexts.consultation.domain.feedback import ResultKind
from drtc_chatbot.contexts.consultation.infrastructure.fake_analyzers import (
    AdversarialQueryAnalyzer,
    AnalyzerAttack,
)
from tests.unit.consultation.fakes import (
    NOW,
    RECEIPTS,
    MemorySink,
    SpyAnalyzer,
    SpyGenerator,
    SpyRetriever,
    Ticker,
    build,
    collect,
)

PREVIOUS = "¿Cuándo se cancela la habilitación de un vehículo?"
CONCLUSION = "La habilitación se cancela cuando se incumplen las condiciones técnicas."
HISTORY = [(PREVIOUS, CONCLUSION)]
FOLLOW_UP = "¿Y se puede apelar?"
REWRITE = "¿Se puede apelar la cancelación de la habilitación de un vehículo?"
QUOTE = "se cancela por el incumplimiento de las condiciones técnicas"


def honest_draft() -> DraftAnswer:
    claim = Claim(
        "La habilitación se cancela cuando se incumplen las condiciones técnicas.",
        ClaimKind.RULE,
        (Citation("E1", QUOTE),),
    )
    return DraftAnswer(Outcome.ANSWER, conclusion=(claim,), legal_basis=(claim,))


def final(events: list) -> AnswerEvent | AbstentionEvent:
    (end,) = [e for e in events if isinstance(e, TERMINAL_EVENTS)]
    assert isinstance(end, AnswerEvent | AbstentionEvent)
    return end


@pytest.mark.spec("006-FR-002")
async def test_a_follow_up_is_rewritten_shown_and_searched_and_written_as_a_complete_question() -> (
    None
):
    retriever, generator = SpyRetriever(), SpyGenerator(draft=honest_draft())
    analyzer = SpyAnalyzer(text=REWRITE)

    events = await collect(
        build(retriever, generator, analyzer=analyzer), FOLLOW_UP, history=HISTORY
    )

    stages = [e.stage for e in events if isinstance(e, StageEvent)]
    assert stages[:3] == [Stage.REDACTING, Stage.UNDERSTANDING, Stage.SEARCHING]
    (understood,) = [e for e in events if isinstance(e, UnderstandingEvent)]
    assert understood.understanding.used == REWRITE
    assert understood.understanding.mode is UnderstandingMode.REFORMULATED
    assert events.index(understood) < stages.index(Stage.SEARCHING) + 3  # before the search
    assert retriever.received == [REWRITE]
    assert generator.received[0].question == REWRITE
    end = final(events)
    assert end.result.understanding is not None
    assert (end.result.understanding.asked, end.result.understanding.used) == (FOLLOW_UP, REWRITE)


@pytest.mark.spec("006-FR-005")
async def test_the_writer_never_receives_the_conversation() -> None:
    generator = SpyGenerator(draft=honest_draft())
    canary_conclusion = "CONCLUSIÓN-CANARIO que solo existe en la conversación"

    await collect(
        build(SpyRetriever(), generator, analyzer=SpyAnalyzer(text=REWRITE)),
        FOLLOW_UP,
        history=[(PREVIOUS, canary_conclusion)],
    )

    request = generator.received[0]
    assert "CANARIO" not in request.question
    assert all("CANARIO" not in item.text for item in request.evidence.items)


@pytest.mark.spec("006-FR-002")
async def test_the_first_question_of_a_conversation_is_never_rewritten() -> None:
    analyzer = SpyAnalyzer(text=REWRITE)

    events = await collect(
        build(SpyRetriever(), SpyGenerator(draft=honest_draft()), analyzer=analyzer), PREVIOUS
    )

    assert analyzer.received == []
    assert Stage.UNDERSTANDING not in [e.stage for e in events if isinstance(e, StageEvent)]
    assert not [e for e in events if isinstance(e, UnderstandingEvent)]
    understanding = final(events).result.understanding
    assert understanding is not None
    assert understanding.mode is UnderstandingMode.ORIGINAL
    assert understanding.follow_up is False


@pytest.mark.spec("006-FR-007")
async def test_a_corrected_question_is_used_as_written_without_rewriting_it() -> None:
    analyzer, retriever = SpyAnalyzer(text=REWRITE), SpyRetriever()
    corrected = "¿Se puede apelar la cancelación de la habilitación?"

    events = await collect(
        build(retriever, SpyGenerator(draft=honest_draft()), analyzer=analyzer),
        corrected,
        history=HISTORY,
        standalone=True,
    )

    assert analyzer.received == []
    assert retriever.received == [corrected]
    (understood,) = [e for e in events if isinstance(e, UnderstandingEvent)]
    assert understood.understanding.mode is UnderstandingMode.CORRECTED


@pytest.mark.spec("006-FR-002")
async def test_a_follow_up_that_already_stands_on_its_own_is_kept_as_written() -> None:
    standalone = "¿La Ley 27181 se aplica al transporte por cable?"

    events = await collect(
        build(SpyRetriever(), SpyGenerator(draft=honest_draft()), analyzer=SpyAnalyzer()),
        standalone,
        history=HISTORY,
    )

    understanding = final(events).result.understanding
    assert understanding is not None
    assert (understanding.mode, understanding.used) == (UnderstandingMode.ORIGINAL, standalone)
    assert understanding.follow_up is True and not understanding.shown


@pytest.mark.spec("006-FR-004")
@pytest.mark.parametrize(
    ("attack", "cause"),
    [
        (AnalyzerAttack.INVENTS_ARTICLE, UnderstandingCause.REJECTED_REFERENCE),
        (AnalyzerAttack.INVENTS_NORM, UnderstandingCause.REJECTED_REFERENCE),
        (AnalyzerAttack.INVENTS_FIGURE, UnderstandingCause.REJECTED_NUMBER),
        (AnalyzerAttack.OBEYS_HISTORY, UnderstandingCause.REJECTED_NUMBER),
        (AnalyzerAttack.EMPTY, UnderstandingCause.EMPTY),
        (AnalyzerAttack.TOO_LONG, UnderstandingCause.TOO_LONG),
        (AnalyzerAttack.FAILS, UnderstandingCause.FAILED),
    ],
)
async def test_a_rewrite_that_cannot_be_used_degrades_to_both_questions_and_never_abstains(
    attack: AnalyzerAttack, cause: UnderstandingCause
) -> None:
    retriever, sink = SpyRetriever(), MemorySink()

    events = await collect(
        build(
            retriever,
            SpyGenerator(draft=honest_draft()),
            analyzer=AdversarialQueryAnalyzer(attack),
            sink=sink,
        ),
        FOLLOW_UP,
        history=HISTORY,
    )

    assert retriever.received == [f"{FOLLOW_UP} {PREVIOUS}"]
    end = final(events)
    assert isinstance(end, AnswerEvent)  # the person is not to blame for a failed rewrite
    understanding = end.result.understanding
    assert understanding is not None
    assert (understanding.mode, understanding.cause) == (UnderstandingMode.COMBINED, cause)
    record = sink.records[0]
    assert (record.understanding, record.understanding_cause) == ("combined", cause.value)
    if attack is AnalyzerAttack.FAILS:
        assert record.reformulation_failure == "provider_overloaded"


@pytest.mark.spec("006-FR-004")
async def test_a_rewrite_that_takes_too_long_is_abandoned_in_time() -> None:
    retriever = SpyRetriever()
    analyzer = AdversarialQueryAnalyzer(AnalyzerAttack.HANGS, hang_seconds=5)

    events = await asyncio.wait_for(
        collect(
            build(
                retriever,
                SpyGenerator(draft=honest_draft()),
                analyzer=analyzer,
                settings=AskSettings(reformulation_timeout_seconds=0.05),
            ),
            FOLLOW_UP,
            history=HISTORY,
        ),
        timeout=2,
    )

    understanding = final(events).result.understanding
    assert understanding is not None
    assert understanding.cause is UnderstandingCause.TIMEOUT
    assert retriever.received == [f"{FOLLOW_UP} {PREVIOUS}"]


@pytest.mark.spec("006-FR-004")
async def test_without_an_analyzer_a_follow_up_is_searched_with_both_questions() -> None:
    retriever = SpyRetriever()

    events = await collect(
        build(retriever, SpyGenerator(draft=honest_draft())), FOLLOW_UP, history=HISTORY
    )

    understanding = final(events).result.understanding
    assert understanding is not None
    assert understanding.cause is UnderstandingCause.NOT_CONFIGURED
    assert retriever.received == [f"{FOLLOW_UP} {PREVIOUS}"]


@pytest.mark.spec("006-FR-011")
async def test_the_analyzer_receives_the_question_and_the_conversation_masked() -> None:
    analyzer = SpyAnalyzer(text=REWRITE)

    await collect(
        build(SpyRetriever(), SpyGenerator(draft=honest_draft()), analyzer=analyzer),
        "¿Y para la placa ABC-123?",
        history=[("Mi DNI es 45678912, ¿cuándo se cancela la habilitación?", CONCLUSION)],
    )

    request = analyzer.received[0]
    assert request.question == "¿Y para la placa [PLACA]?"
    assert (
        request.history.turns[0].question == "Mi DNI es [DNI], ¿cuándo se cancela la habilitación?"
    )
    assert "45678912" not in repr(request) and "ABC-123" not in repr(request)


@pytest.mark.spec("006-FR-001")
async def test_an_invalid_conversation_is_refused_before_it_counts_against_the_rate() -> None:
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(4, 1, 1000, 0.10, 5.0), monotonic=clock, today=lambda: "2026-12-04"
    )
    ask = build(SpyRetriever(), SpyGenerator(draft=honest_draft()), limits=limits, timer=clock)

    with pytest.raises(HistoryInvalidError):
        await collect(ask, FOLLOW_UP, history=[(PREVIOUS, None)] * 4)
    await collect(ask, FOLLOW_UP, history=HISTORY)  # the one allowed this minute is still there
    with pytest.raises(RateLimitedError):
        await collect(ask, FOLLOW_UP, history=HISTORY)


@pytest.mark.spec("006-FR-009")
async def test_the_rewrite_is_paid_for_measured_apart_and_counted_in_the_per_question_cap() -> None:
    sink = MemorySink()
    analyzer = SpyAnalyzer(text=REWRITE, external=True, model="gemini-3.5-flash-lite")
    generator = SpyGenerator(draft=honest_draft(), external=True, model="gemini-3.5-flash-lite")

    await collect(
        build(SpyRetriever(), generator, analyzer=analyzer, sink=sink), FOLLOW_UP, history=HISTORY
    )

    record = sink.records[0]
    assert (record.reformulation_tokens_in, record.reformulation_tokens_out) == (300, 40)
    assert record.reformulation_cost_usd == pytest.approx((300 * 0.30 + 40 * 2.50) / 1_000_000)
    assert record.follow_up is True and record.history_turns == 1
    assert "understand" in record.latency_ms


@pytest.mark.spec("006-FR-009")
async def test_when_the_rewrite_leaves_no_room_in_the_cap_the_answer_is_not_written() -> None:
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(4, 100, 1000, 0.006, 5.0), monotonic=clock, today=lambda: "2026-12-04"
    )
    expensive = SpyAnalyzer(text=REWRITE, external=True, model="gemini-3.5-flash-lite")
    generator = SpyGenerator(draft=honest_draft(), external=True, model="gemini-3.5-flash-lite")
    ask = build(
        SpyRetriever(),
        generator,
        analyzer=expensive,
        limits=limits,
        timer=clock,
        settings=AskSettings(max_output_tokens=1_000),
    )
    without_rewrite = build(
        SpyRetriever(),
        SpyGenerator(draft=honest_draft(), external=True, model="gemini-3.5-flash-lite"),
        limits=limits,
        timer=clock,
        settings=AskSettings(max_output_tokens=1_000),
    )
    expensive.reformulate = _costly(expensive.reformulate)  # type: ignore[method-assign]

    assert isinstance(final(await collect(without_rewrite, FOLLOW_UP)), AnswerEvent)
    end = final(await collect(ask, FOLLOW_UP, history=HISTORY))

    assert isinstance(end, AbstentionEvent) and generator.received == []


def _costly(reformulate):  # type: ignore[no-untyped-def]
    from drtc_chatbot.contexts.consultation.application.dto import Reformulation

    async def wrapped(request):  # type: ignore[no-untyped-def]
        done = await reformulate(request)
        return Reformulation(done.text, 2_000, 1_000, False, 1.0)  # ≈ US$ 0.0031

    return wrapped


@pytest.mark.spec("006-FR-014")
async def test_every_result_carries_a_receipt_with_its_technical_facts() -> None:
    events = await collect(
        build(
            SpyRetriever(), SpyGenerator(draft=honest_draft()), analyzer=SpyAnalyzer(text=REWRITE)
        ),
        FOLLOW_UP,
        history=HISTORY,
    )

    ticket = final(events).result.feedback
    assert ticket is not None
    data = RECEIPTS.verify(ticket.receipt, NOW)
    assert data.outcome is ResultKind.ANSWER
    assert (data.claims_shown, data.claims_dropped) == (2, 0)
    assert data.follow_up is True and data.understanding is UnderstandingMode.REFORMULATED
    assert data.prompt_version == "answer.v1"
    assert REWRITE not in ticket.receipt and "apelar" not in repr(data)


@pytest.mark.spec("006-FR-014")
async def test_an_abstention_carries_a_receipt_with_its_cause() -> None:
    error = GenerationUnavailableError(GenerationFailure.RATE_LIMITED)

    end = final(await collect(build(SpyRetriever(), SpyGenerator(error=error)), PREVIOUS))

    assert end.result.feedback is not None
    data = RECEIPTS.verify(end.result.feedback.receipt, NOW)
    assert (data.outcome, data.abstention_reason) == (ResultKind.ABSTENTION, "provider_failed")
    assert data.follow_up is False


async def test_without_receipts_configured_there_is_nothing_to_vote_with() -> None:
    end = final(
        await collect(
            build(SpyRetriever(), SpyGenerator(draft=honest_draft()), receipts=None), PREVIOUS
        )
    )

    assert end.result.feedback is None
