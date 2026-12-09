"""The consultation end to end with scripted ports: every branch of the transition diagram."""

import asyncio

import pytest

from drtc_chatbot.contexts.consultation.application.ask_question import AskSettings
from drtc_chatbot.contexts.consultation.application.dto import (
    TERMINAL_EVENTS,
    AbstentionEvent,
    AnswerEvent,
    ErrorEvent,
    SourceRole,
    SourcesEvent,
    Stage,
    StageEvent,
)
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.contexts.consultation.domain.abstention import AbstentionPolicy
from drtc_chatbot.contexts.consultation.domain.answer import (
    AbstentionReason,
    Citation,
    Claim,
    ClaimKind,
    DraftAnswer,
    Outcome,
)
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
    QuestionInvalidError,
    RateLimitedError,
)
from tests.unit.consultation.factories import RENAT_70
from tests.unit.consultation.fakes import (
    ACTOR,
    MemorySink,
    SpyGenerator,
    SpyRetriever,
    Ticker,
    build,
    collect,
    default_evidence,
)

QUESTION = "¿Cuándo se cancela la habilitación de un vehículo?"
QUOTE = "se cancela por el incumplimiento de las condiciones técnicas"


def honest_draft() -> DraftAnswer:
    claim = Claim(
        "La habilitación se cancela cuando se incumplen las condiciones técnicas.",
        ClaimKind.RULE,
        (Citation("E1", QUOTE),),
    )
    return DraftAnswer(Outcome.ANSWER, conclusion=(claim,), legal_basis=(claim,))


def terminal(events: list) -> object:
    ends = [e for e in events if isinstance(e, TERMINAL_EVENTS)]
    assert len(ends) == 1, "exactly one terminal event"
    assert events[-1] is ends[0], "and it is the last one"
    return ends[0]


# ------------------------------------------------------------------------------------------ the happy path
@pytest.mark.spec("005-FR-001")
async def test_a_validated_answer_arrives_after_the_stages_and_the_sources() -> None:
    sink = MemorySink()
    events = await collect(
        build(SpyRetriever(), SpyGenerator(draft=honest_draft()), sink=sink), QUESTION
    )

    assert [e.stage for e in events if isinstance(e, StageEvent)] == [
        Stage.REDACTING,
        Stage.SEARCHING,
        Stage.READING,
        Stage.DRAFTING,
        Stage.VALIDATING,
    ]
    index = {type(e).__name__: i for i, e in reversed(list(enumerate(events)))}
    assert index["SourcesEvent"] < next(
        i for i, e in enumerate(events) if e == StageEvent(Stage.DRAFTING)
    )
    end = terminal(events)
    assert isinstance(end, AnswerEvent)
    assert end.result.outcome == "answer"
    assert end.result.answer is not None and end.result.answer.omitted_claims == 0
    assert [(s.id, s.role) for s in end.result.sources] == [
        ("E1", SourceRole.SUPPORT)
    ]  # only what was cited
    assert end.result.sources[0].citation == "ds-017-2009-mtc, articulo:70"
    assert sink.records[0].outcome == "answer" and sink.records[0].claims_validated == 2


@pytest.mark.spec("005-FR-005")
async def test_the_sources_event_carries_citations_only_never_the_text_of_the_passage() -> None:
    events = await collect(build(SpyRetriever(), SpyGenerator(draft=honest_draft())), QUESTION)

    sources = next(e for e in events if isinstance(e, SourcesEvent))
    assert [s.id for s in sources.sources] == ["E1", "E2"]
    assert RENAT_70 not in repr(sources)
    assert all(not hasattr(s, "text") for s in sources.sources)


# --------------------------------------------------------------------------------------------- privacy
@pytest.mark.spec("005-FR-027")
async def test_retrieval_and_the_provider_only_ever_see_the_redacted_question() -> None:
    retriever, generator = SpyRetriever(), SpyGenerator(draft=honest_draft())

    await collect(
        build(retriever, generator),
        "Mi DNI es 45678912, ¿cuándo se cancela la habilitación? Placa ABC-123",
    )

    assert retriever.received == [
        "Mi DNI es [DNI], ¿cuándo se cancela la habilitación? Placa [PLACA]"
    ]
    assert generator.received[0].question == retriever.received[0]
    assert "45678912" not in repr(generator.received[0]) and "ABC-123" not in repr(
        generator.received[0]
    )


@pytest.mark.spec("005-FR-027")
async def test_the_person_is_told_what_was_hidden_and_the_metrics_only_count_it() -> None:
    sink = MemorySink()
    events = await collect(
        build(SpyRetriever(), SpyGenerator(draft=honest_draft()), sink=sink),
        "DNI 45678912 ¿habilitación?",
    )

    end = terminal(events)
    assert [(r.kind.value, r.count) for r in end.result.redactions] == [("dni", 1)]
    assert sink.records[0].redactions == {"dni": 1}
    assert "45678912" not in repr(sink.records)


@pytest.mark.spec("005-FR-001")
async def test_an_invalid_question_is_refused_before_any_event_and_before_any_port_is_called() -> (
    None
):
    retriever = SpyRetriever()
    use_case = build(retriever, SpyGenerator(draft=honest_draft()))

    with pytest.raises(QuestionInvalidError):
        await collect(use_case, "   ")
    with pytest.raises(QuestionInvalidError):
        await collect(use_case, "x" * 601)

    assert retriever.received == []


# --------------------------------------------------------------------------------------------- abstain
@pytest.mark.spec("005-FR-025")
async def test_with_the_meaning_search_degraded_nothing_is_written_and_the_words_found_show_as_related() -> (
    None
):
    generator = SpyGenerator(draft=honest_draft())
    retriever = SpyRetriever(default_evidence(degraded=("vector_unavailable",), similarity=None))

    events = await collect(build(retriever, generator), QUESTION)

    end = terminal(events)
    assert (
        isinstance(end, AbstentionEvent)
        and end.result.abstention.reason is AbstentionReason.SEARCH_DEGRADED
    )
    assert {s.role for s in end.result.sources} == {SourceRole.RELATED} and len(
        end.result.sources
    ) == 2
    assert generator.received == []
    assert StageEvent(Stage.DRAFTING) not in events


@pytest.mark.spec("005-FR-022")
async def test_without_any_evidence_it_abstains_with_no_sources_and_never_calls_the_model() -> None:
    from drtc_chatbot.contexts.consultation.application.dto import RetrievedEvidence

    generator = SpyGenerator(draft=honest_draft())
    retriever = SpyRetriever(RetrievedEvidence((), None, None))

    end = terminal(await collect(build(retriever, generator), QUESTION))

    assert (
        end.result.abstention.reason is AbstentionReason.INSUFFICIENT_EVIDENCE
        and end.result.sources == ()
    )
    assert generator.received == []


@pytest.mark.spec("005-FR-022")
@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        (Outcome.OUT_OF_SCOPE, AbstentionReason.OUT_OF_SCOPE),
        (Outcome.INSUFFICIENT_EVIDENCE, AbstentionReason.INSUFFICIENT_EVIDENCE),
    ],
)
async def test_when_the_model_says_it_cannot_the_abstention_has_its_own_cause_and_no_sources(
    outcome: Outcome, reason: AbstentionReason
) -> None:
    draft = DraftAnswer(outcome, missing_information="El tipo de vehículo")

    end = terminal(await collect(build(SpyRetriever(), SpyGenerator(draft=draft)), QUESTION))

    assert end.result.abstention.reason is reason and end.result.sources == ()
    assert end.result.abstention.missing_information == (
        "El tipo de vehículo" if reason is AbstentionReason.INSUFFICIENT_EVIDENCE else None
    )


@pytest.mark.spec("005-FR-019")
async def test_an_unsupported_conclusion_is_an_abstention_with_the_unsupported_cause_and_the_drop_counted() -> (
    None
):
    bad = Claim("Se cancela siempre.", ClaimKind.RULE, (Citation("E99", None),))
    sink = MemorySink()

    end = terminal(
        await collect(
            build(
                SpyRetriever(),
                SpyGenerator(draft=DraftAnswer(Outcome.ANSWER, conclusion=(bad,))),
                sink=sink,
            ),
            QUESTION,
        )
    )

    assert (
        end.result.abstention.reason is AbstentionReason.UNSUPPORTED_CLAIMS
        and end.result.sources == ()
    )
    assert sink.records[0].claims_dropped == {"unknown_evidence_id": 1}


@pytest.mark.spec("005-FR-019")
async def test_a_dropped_supporting_claim_gives_a_partial_answer_that_says_how_many_were_left_out() -> (
    None
):
    good = honest_draft().conclusion[0]
    bad = Claim("El plazo es de 9999 días.", ClaimKind.RULE, (Citation("E1", QUOTE),))
    draft = DraftAnswer(Outcome.ANSWER, conclusion=(good,), legal_basis=(good,), analysis=(bad,))

    end = terminal(await collect(build(SpyRetriever(), SpyGenerator(draft=draft)), QUESTION))

    assert isinstance(end, AnswerEvent) and end.result.answer.omitted_claims == 1


# ------------------------------------------------------------------------------------------- the provider
@pytest.mark.spec("005-FR-024")
@pytest.mark.parametrize(
    "failure",
    [GenerationFailure.TIMEOUT, GenerationFailure.QUOTA_EXHAUSTED, GenerationFailure.TRUNCATED],
)
async def test_when_the_provider_fails_the_sources_found_are_shown_as_related_and_nothing_is_invented(
    failure: GenerationFailure,
) -> None:
    sink = MemorySink()
    generator = SpyGenerator(error=GenerationUnavailableError(failure))

    end = terminal(await collect(build(SpyRetriever(), generator, sink=sink), QUESTION))

    assert end.result.abstention.reason is AbstentionReason.PROVIDER_FAILED
    assert {s.role for s in end.result.sources} == {SourceRole.RELATED}
    assert sink.records[0].failure == failure.value


@pytest.mark.spec("005-FR-024")
async def test_with_no_provider_configured_it_degrades_to_the_sources() -> None:
    end = terminal(await collect(build(SpyRetriever(), None), QUESTION))

    assert end.result.abstention.reason is AbstentionReason.PROVIDER_FAILED
    assert end.result.generator.provider == "none"
    assert len(end.result.sources) == 2


@pytest.mark.spec("005-FR-024")
async def test_a_provider_that_takes_too_long_is_cut_off_and_degrades() -> None:
    generator = SpyGenerator(draft=honest_draft(), delay=5.0)
    use_case = build(SpyRetriever(), generator, settings=AskSettings(answer_timeout_seconds=0.05))

    end = terminal(await collect(use_case, QUESTION))

    assert end.result.abstention.reason is AbstentionReason.PROVIDER_FAILED
    assert generator.cancelled


@pytest.mark.spec("005-FR-024")
async def test_when_the_time_budget_is_already_spent_the_provider_is_not_called() -> None:
    clock = Ticker()

    class SlowRetriever(SpyRetriever):
        async def retrieve(self, actor, question, *, max_units):  # type: ignore[no-untyped-def]
            clock.now += 61  # the search alone used the whole budget
            return await super().retrieve(actor, question, max_units=max_units)

    generator = SpyGenerator(draft=honest_draft())

    end = terminal(await collect(build(SlowRetriever(), generator, timer=clock), QUESTION))

    assert (
        end.result.abstention.reason is AbstentionReason.PROVIDER_FAILED
        and generator.received == []
    )


@pytest.mark.spec("005-FR-030")
async def test_an_external_model_that_could_cost_more_than_the_cap_is_not_called() -> None:
    generator = SpyGenerator(
        draft=honest_draft(), external=True, provider="openai", model="gpt-6.2-astra"
    )
    sink = MemorySink()

    end = terminal(await collect(build(SpyRetriever(), generator, sink=sink), QUESTION))

    assert (
        end.result.abstention.reason is AbstentionReason.PROVIDER_FAILED
        and generator.received == []
    )
    assert sink.records[0].failure == "cost_cap"


@pytest.mark.spec("005-FR-030")
async def test_a_cheap_external_model_passes_and_its_real_cost_is_recorded_and_counted() -> None:
    generator = SpyGenerator(
        draft=honest_draft(), external=True, provider="openai", model="gpt-6-luna"
    )
    sink = MemorySink()

    end = terminal(await collect(build(SpyRetriever(), generator, sink=sink), QUESTION))

    assert isinstance(end, AnswerEvent)
    assert sink.records[0].cost_usd == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1_000_000)
    assert end.result.generator.provider == "openai"


async def test_an_external_model_with_no_known_price_is_not_called() -> None:
    generator = SpyGenerator(
        draft=honest_draft(), external=True, provider="openai", model="gpt-9-imaginary"
    )

    end = terminal(await collect(build(SpyRetriever(), generator), QUESTION))

    assert (
        end.result.abstention.reason is AbstentionReason.PROVIDER_FAILED
        and generator.received == []
    )


# ---------------------------------------------------------------------------------------- gate 1 / limits
@pytest.mark.spec("005-FR-022")
async def test_the_similarity_gate_only_observes_by_default_and_records_it() -> None:
    sink = MemorySink()
    policy = AbstentionPolicy(min_similarity_by_model={"gemini-embedding-2": 0.95})
    retriever = SpyRetriever(default_evidence(similarity=0.7))

    end = terminal(
        await collect(
            build(retriever, SpyGenerator(draft=honest_draft()), sink=sink, policy=policy), QUESTION
        )
    )

    assert isinstance(end, AnswerEvent) and sink.records[0].gate1_observed is True


@pytest.mark.spec("005-FR-022")
async def test_an_enforced_gate_stops_a_low_similarity_before_spending_anything() -> None:
    policy = AbstentionPolicy(min_similarity_by_model={"gemini-embedding-2": 0.95}, enforce=True)
    generator = SpyGenerator(draft=honest_draft())

    end = terminal(
        await collect(
            build(SpyRetriever(default_evidence(similarity=0.7)), generator, policy=policy),
            QUESTION,
        )
    )

    assert (
        end.result.abstention.reason is AbstentionReason.INSUFFICIENT_EVIDENCE
        and generator.received == []
    )


@pytest.mark.spec("005-FR-030")
async def test_the_rate_limit_refuses_before_any_event() -> None:
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(4, 1, 100, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )
    use_case = build(SpyRetriever(), SpyGenerator(draft=honest_draft()), limits=limits, timer=clock)
    await collect(use_case, QUESTION)

    with pytest.raises(RateLimitedError):
        await collect(use_case, QUESTION)


@pytest.mark.spec("005-FR-031")
async def test_closing_the_stream_cancels_the_provider_call_and_returns_the_slot() -> None:
    generator = SpyGenerator(draft=honest_draft(), delay=30.0)
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(1, 100, 1000, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )
    use_case = build(SpyRetriever(), generator, limits=limits, timer=clock)

    stream = use_case.execute(ACTOR, QUESTION)
    async for event in stream:
        if event == StageEvent(Stage.DRAFTING):
            task = asyncio.ensure_future(stream.__anext__())  # now waiting inside the provider call
            await asyncio.sleep(0.05)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            break
    await stream.aclose()

    assert generator.cancelled
    assert limits.running == 0


# ----------------------------------------------------------------------------------------- unexpected
@pytest.mark.spec("005-FR-029")
async def test_an_unexpected_failure_is_one_error_event_with_a_generic_message_and_the_slot_returns() -> (
    None
):
    sink = MemorySink()
    retriever = SpyRetriever(
        error=RuntimeError("boom with ¿Cuándo se cancela la habilitación? inside")
    )
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(1, 100, 1000, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )

    events = await collect(
        build(retriever, SpyGenerator(draft=honest_draft()), sink=sink, limits=limits, timer=clock),
        QUESTION,
    )

    end = terminal(events)
    assert isinstance(end, ErrorEvent) and end.code == "internal_error"
    assert "boom" not in end.message and "habilitación" not in end.message
    assert sink.records[0].outcome == "error" and limits.running == 0


async def test_every_consultation_records_exactly_one_metrics_event_with_stage_latencies() -> None:
    sink = MemorySink()
    await collect(build(SpyRetriever(), SpyGenerator(draft=honest_draft()), sink=sink), QUESTION)

    assert len(sink.records) == 1
    assert {"retrieve", "evidence", "draft", "validate", "total"} <= sink.records[
        0
    ].latency_ms.keys()
    assert sink.records[0].evidence_items == 2 and sink.records[0].question_chars == len(QUESTION)


@pytest.mark.spec("005-FR-005")
async def test_the_sources_found_are_the_passages_the_search_matched_and_not_the_context_read_around_them() -> (
    None
):
    from drtc_chatbot.contexts.consultation.application.dto import RetrievedEvidence, RetrievedUnit
    from tests.unit.consultation.fakes import retrieved_node

    unit = RetrievedUnit(
        "articulo:70",
        (
            retrieved_node("articulo:70", RENAT_70, matched=True),
            *(
                retrieved_node(
                    f"articulo:70/numeral:{n}", f"texto de contexto número {n} " * 4, matched=False
                )
                for n in range(1, 6)
            ),
        ),
    )
    retriever = SpyRetriever(RetrievedEvidence((unit,), 0.8, "m"))

    events = await collect(build(retriever, SpyGenerator(draft=honest_draft())), QUESTION)

    found = next(e for e in events if isinstance(e, SourcesEvent))
    assert [s.path for s in found.sources] == [
        "articulo:70"
    ]  # the five context nodes are read, not listed


@pytest.mark.spec("005-FR-005")
async def test_no_more_than_eight_sources_are_listed_as_found() -> None:
    from drtc_chatbot.contexts.consultation.application.ask_question import MAX_FOUND_SOURCES
    from drtc_chatbot.contexts.consultation.application.dto import RetrievedEvidence, RetrievedUnit
    from tests.unit.consultation.fakes import retrieved_node

    units = tuple(
        RetrievedUnit(
            f"articulo:{n}",
            (retrieved_node(f"articulo:{n}", f"texto del artículo {n} con palabras suficientes"),),
        )
        for n in range(1, 13)
    )
    retriever = SpyRetriever(RetrievedEvidence(units, 0.8, "m"))

    events = await collect(build(retriever, None), QUESTION)

    found = next(e for e in events if isinstance(e, SourcesEvent))
    assert len(found.sources) == MAX_FOUND_SOURCES == 8
    assert [s.id for s in found.sources][:2] == ["E1", "E2"]  # the most relevant first
