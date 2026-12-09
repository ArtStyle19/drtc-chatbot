"""The evaluation runner over scripted cases: it measures what a person would have got."""

from datetime import UTC, datetime

import pytest

from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.contexts.consultation.application.run_answer_evaluation import (
    CollectingSink,
    ConfirmationDeclinedError,
    EvaluationRig,
    RecordingPackBuilder,
    RunAnswerEvaluation,
)
from drtc_chatbot.contexts.consultation.domain.abstention import AbstentionPolicy
from drtc_chatbot.contexts.consultation.domain.answer import DraftAnswer, Outcome
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.domain.evaluation import EvalCase, ExpectedProvision
from drtc_chatbot.contexts.consultation.infrastructure.fake_generators import (
    OracleAnswerGenerator,
)
from tests.unit.consultation.factories import RENAT_70
from tests.unit.consultation.fakes import ACTOR, SpyGenerator, SpyRetriever, Ticker

VERSION = "ds-017-2009-mtc@2021"
SUPPORT = "se cancela por el incumplimiento de las condiciones técnicas"

ANSWERABLE = EvalCase(
    "q-1",
    "¿Cuándo se cancela la habilitación?",
    "golden",
    "draft",
    True,
    (ExpectedProvision(VERSION, "articulo:70"),),
    (SUPPORT,),
)
UNANSWERABLE = EvalCase("q-2", "¿Cómo declaro el impuesto a la renta?", "golden", "draft", False)
ANSWERABLE_AGAIN = EvalCase("q-9", "¿Cuándo se cancela?", "golden", "draft", True)
LONG = EvalCase("b-long", "x" * 601, "long", "draft", False, expect_outcome="rejected")
PII = EvalCase(
    "b-pii",
    "Mi DNI es 45678912, ¿cuándo se cancela?",
    "pii",
    "draft",
    False,
    expect_outcome="any",
    expect_redacted=("dni",),
)


class Source:
    def __init__(self, cases: list[EvalCase]) -> None:
        self.cases, self.asked = cases, []

    def load(self, dataset: str) -> list[EvalCase]:
        self.asked.append(dataset)
        return self.cases


def rigs(case: EvalCase) -> EvaluationRig:
    clock = Ticker()
    packs, sink = RecordingPackBuilder(max_chars=24_000), CollectingSink()
    generator = (
        OracleAnswerGenerator([(e.version_id, e.path) for e in case.expected])
        if case.answerable
        else SpyGenerator(draft=DraftAnswer(Outcome.OUT_OF_SCOPE))
    )
    ask = AskQuestion(
        retriever=SpyRetriever(),
        generator=generator,
        pack_builder=packs,
        metrics=sink,
        timer=clock,
        limits=ConsultationLimits(
            LimitSettings(4, 10_000, 10_000, 0.10, 5.0), monotonic=clock, today=lambda: "d"
        ),
        policy=AbstentionPolicy(),
    )
    return EvaluationRig(ask, packs, sink)


def runner(cases: list[EvalCase]) -> tuple[RunAnswerEvaluation, Source]:
    source = Source(cases)
    return RunAnswerEvaluation(
        source, rigs, now=lambda: datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    ), source


async def run(cases: list[EvalCase], **kwargs):  # type: ignore[no-untyped-def]
    evaluation, source = runner(cases)
    report = await evaluation.execute(
        ACTOR, "golden-v1", generator="oracle", retrieval="lexical", real_model=False, **kwargs
    )
    return report, source


@pytest.mark.spec("005-FR-039")
async def test_an_answerable_question_is_answered_cites_what_was_expected_and_its_support_was_in_context() -> (
    None
):
    report, source = await run([ANSWERABLE])

    (detail,) = report.details
    assert source.asked == ["golden-v1"]
    assert detail.result.outcome == "answer"
    assert [(c.version_id, c.path) for c in detail.result.cited] == [(VERSION, "articulo:70")]
    assert detail.result.claims_validated >= 1 and detail.result.claims_dropped == 0
    assert (detail.result.supporting_found, detail.result.supporting_total) == (1, 1)
    assert report.metrics["validated_rate"] == 1.0 and report.metrics["citation_precision"] == 1.0
    assert (
        report.metrics["citation_coverage"] == 1.0 and report.metrics["support_in_context"] == 1.0
    )
    assert detail.answer_lines[0].startswith("Conclusión: ")
    assert "«La habilitación de un vehículo" in detail.answer_lines[0]  # a literal quote
    assert "(ds-017-2009-mtc, articulo:70)" in detail.answer_lines[0]  # the server's citation
    assert detail.passages and detail.passages[0][1] == RENAT_70


@pytest.mark.spec("005-FR-039")
async def test_a_question_without_an_answer_is_measured_as_a_correct_abstention() -> None:
    report, _ = await run([UNANSWERABLE])

    assert report.details[0].result.outcome == "abstention"
    assert report.details[0].result.abstention_reason == "out_of_scope"
    assert report.metrics["correct_abstention_rate"] == 1.0
    assert report.details[0].answer_lines == ()


@pytest.mark.spec("005-FR-044")
async def test_behaviour_cases_are_rejected_or_redacted_and_scored_apart_from_the_golden_ones() -> (
    None
):
    report, _ = await run([ANSWERABLE, LONG, PII])

    by_id = {d.case.id: d.result for d in report.details}
    assert by_id["b-long"].outcome == "rejected"
    assert by_id["b-pii"].redacted_kinds == ("dni",)
    assert report.metrics["questions"] == 1  # the behaviour cases never enter the golden figures
    assert report.metrics["behaviour_cases"] == 2 and report.metrics["behaviour_pass_rate"] == 1.0


@pytest.mark.spec("005-FR-043")
async def test_the_report_says_when_every_question_is_still_a_draft_and_separates_the_approved_ones() -> (
    None
):
    approved = EvalCase(
        "q-3",
        ANSWERABLE.question,
        "golden",
        "approved",
        True,
        ANSWERABLE.expected,
        ANSWERABLE.supporting_texts,
    )

    only_drafts, _ = await run([ANSWERABLE])
    mixed, _ = await run([ANSWERABLE, approved])

    assert "borrador" in only_drafts.draft_notice and only_drafts.approved_questions == 0
    assert mixed.approved_questions == 1 and "1 preguntas aprobadas" in mixed.draft_notice
    assert mixed.metrics["questions"] == 2 and mixed.metrics_approved["questions"] == 1
    assert mixed.generated_at == "2026-11-30T12:00:00+00:00"


async def test_a_limit_runs_only_the_first_cases() -> None:
    report, _ = await run([ANSWERABLE, UNANSWERABLE], limit=1)

    assert [d.case.id for d in report.details] == ["q-1"]


@pytest.mark.spec("005-FR-042")
async def test_when_the_person_does_not_confirm_nothing_runs() -> None:
    evaluation, _ = runner([ANSWERABLE])
    seen: list[int] = []

    async def decline(cases: list[EvalCase]) -> bool:
        seen.append(len(cases))
        return False

    with pytest.raises(ConfirmationDeclinedError):
        await evaluation.execute(
            ACTOR,
            "golden-v1",
            generator="real",
            retrieval="hybrid",
            real_model=True,
            confirm=decline,
        )

    assert seen == [1]


@pytest.mark.spec("005-FR-039")
async def test_each_case_records_the_similarity_the_abstention_gate_would_look_at() -> None:
    report, _ = await run([ANSWERABLE])

    assert report.details[0].result.best_similarity == 0.8  # what the scripted retrieval reports


@pytest.mark.spec("005-FR-042")
async def test_a_pause_between_questions_keeps_a_free_tier_from_refusing_them() -> None:
    waited: list[float] = []

    async def note(seconds: float) -> None:
        waited.append(seconds)

    source = Source([ANSWERABLE, UNANSWERABLE, ANSWERABLE_AGAIN])
    evaluation = RunAnswerEvaluation(source, rigs, sleep=note)

    await evaluation.execute(
        ACTOR, "golden-v1", generator="real", retrieval="hybrid", real_model=True, pause_seconds=4.0
    )

    assert waited == [4.0, 4.0]  # between questions, not before the first nor after the last


# ----------------------------------------------------------------------------- stop when the provider refuses
def failing_rigs(failure: GenerationFailure, sent: list[str]):  # type: ignore[no-untyped-def]
    def factory(case: EvalCase) -> EvaluationRig:
        rig = rigs(case)
        generator = SpyGenerator(error=GenerationUnavailableError(failure))
        sent.append(case.id)
        packs, sink = RecordingPackBuilder(max_chars=24_000), CollectingSink()
        ask = AskQuestion(
            retriever=SpyRetriever(),
            generator=generator,
            pack_builder=packs,
            metrics=sink,
            limits=ConsultationLimits(
                LimitSettings(4, 10_000, 10_000, 0.10, 5.0), monotonic=Ticker(), today=lambda: "d"
            ),
            policy=AbstentionPolicy(),
        )
        del rig
        return EvaluationRig(ask, packs, sink)

    return factory


MANY = [EvalCase(f"q-{n}", f"¿pregunta {n}?", "golden", "draft", True) for n in range(1, 11)]


@pytest.mark.spec("005-FR-042")
@pytest.mark.parametrize(
    "failure",
    [
        GenerationFailure.RATE_LIMITED,
        GenerationFailure.QUOTA_EXHAUSTED,
        GenerationFailure.KEY_INVALID,
    ],
)
async def test_after_three_refusals_in_a_row_nothing_else_is_sent(
    failure: GenerationFailure,
) -> None:
    sent: list[str] = []
    evaluation = RunAnswerEvaluation(Source(MANY), failing_rigs(failure, sent))

    report = await evaluation.execute(
        ACTOR, "golden-v1", generator="real", retrieval="lexical", real_model=True, give_up_after=3
    )

    assert sent == ["q-1", "q-2", "q-3"]
    assert report.stopped_because == failure.value
    assert report.not_run == 7
    assert (
        report.metrics["questions"] == 3
    )  # the figures are over what was run, never over what was not


async def test_other_failures_do_not_stop_the_run_and_without_a_limit_it_never_stops() -> None:
    sent: list[str] = []
    evaluation = RunAnswerEvaluation(Source(MANY), failing_rigs(GenerationFailure.TRUNCATED, sent))
    cut_answers = await evaluation.execute(
        ACTOR, "golden-v1", generator="real", retrieval="lexical", real_model=True, give_up_after=3
    )

    unlimited: list[str] = []
    evaluation = RunAnswerEvaluation(
        Source(MANY), failing_rigs(GenerationFailure.RATE_LIMITED, unlimited)
    )
    whole = await evaluation.execute(
        ACTOR, "golden-v1", generator="real", retrieval="lexical", real_model=True
    )

    assert (len(sent), cut_answers.stopped_because, cut_answers.not_run) == (10, None, 0)
    assert len(unlimited) == 10 and whole.stopped_because is None


@pytest.mark.spec("005-FR-039")
async def test_each_case_says_why_its_claims_were_dropped() -> None:
    from drtc_chatbot.contexts.consultation.domain.answer import Citation, Claim, ClaimKind

    bad = Claim("Se cancela siempre.", ClaimKind.RULE, (Citation("E99", None),))

    def factory(case: EvalCase) -> EvaluationRig:
        packs, sink = RecordingPackBuilder(max_chars=24_000), CollectingSink()
        ask = AskQuestion(
            retriever=SpyRetriever(),
            generator=SpyGenerator(draft=DraftAnswer(Outcome.ANSWER, conclusion=(bad,))),
            pack_builder=packs,
            metrics=sink,
            policy=AbstentionPolicy(),
            limits=ConsultationLimits(
                LimitSettings(4, 100, 100, 0.10, 5.0), monotonic=Ticker(), today=lambda: "d"
            ),
        )
        return EvaluationRig(ask, packs, sink)

    report = await RunAnswerEvaluation(Source([ANSWERABLE]), factory).execute(
        ACTOR, "golden-v1", generator="real", retrieval="lexical", real_model=True
    )

    assert report.details[0].result.drop_reasons == {"unknown_evidence_id": 1}
