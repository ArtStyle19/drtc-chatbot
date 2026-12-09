"""Use case: run the consultation over every case of a dataset and measure it (spec 005, stage S3).

It talks to the consultation exactly like a client would (``AskQuestion``), one fresh rig per case, so that what
is measured is what a person would get. The generator, the retrieval and the injection of the expected provisions
(the oracle) are decided by the rig factory the composition root supplies: this module knows none of them.
"""

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion
from drtc_chatbot.contexts.consultation.application.dto import (
    AbstentionEvent,
    AnswerEvent,
    ConsultationResult,
    ErrorEvent,
    RetrievedEvidence,
    SourceView,
)
from drtc_chatbot.contexts.consultation.application.evidence_pack import EvidencePackBuilder
from drtc_chatbot.contexts.consultation.application.metrics import ConsultationMetrics
from drtc_chatbot.contexts.consultation.application.ports import GoldenCaseSource
from drtc_chatbot.contexts.consultation.application.report import AnswersReport, CaseDetail
from drtc_chatbot.contexts.consultation.domain.answer import Section
from drtc_chatbot.contexts.consultation.domain.errors import QuestionInvalidError
from drtc_chatbot.contexts.consultation.domain.evaluation import (
    CaseResult,
    CitedProvision,
    EvalCase,
    compute_metrics,
    supporting_found,
)
from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack
from drtc_chatbot.shared_kernel.application import Actor

_SECTION_TITLES = {
    Section.CONCLUSION: "Conclusión",
    Section.LEGAL_BASIS: "Fundamento",
    Section.ANALYSIS: "Análisis",
    Section.EXCEPTIONS_AND_LIMITS: "Excepciones y límites",
}


# Refusals that sending the next question will not fix: no point (and no right) to keep sending.
_REFUSALS = frozenset(
    {
        "rate_limited",
        "quota_exhausted",
        "key_invalid",
        "forbidden",
        "model_unknown",
        "search_degraded",
    }
)


def refusal_of(result: CaseResult, *, retrieval: str) -> str | None:
    if result.failure in _REFUSALS:
        return result.failure
    # In a hybrid run a degraded search means the embeddings provider refused the question.
    if retrieval == "hybrid" and result.abstention_reason == "search_degraded":
        return "search_degraded"
    return None


class RecordingPackBuilder(EvidencePackBuilder):
    """Remembers the last pack it built: the evaluation needs to see what the model read."""

    def __init__(self, *, max_chars: int) -> None:
        super().__init__(max_chars=max_chars)
        self.last: EvidencePack | None = None

    def build(self, evidence: RetrievedEvidence) -> EvidencePack:
        self.last = super().build(evidence)
        return self.last


class CollectingSink:
    """Keeps the metrics of the consultation it measures."""

    def __init__(self) -> None:
        self.last: ConsultationMetrics | None = None

    def record(self, metrics: ConsultationMetrics) -> None:
        self.last = metrics


@dataclass(frozen=True, slots=True)
class EvaluationRig:
    """One consultation wired for measuring: the use case plus the eyes on its pack and metrics."""

    ask: AskQuestion
    packs: RecordingPackBuilder
    sink: CollectingSink


RigFactory = Callable[[EvalCase], EvaluationRig]


async def run_case(rig: EvaluationRig, actor: Actor, case: EvalCase) -> CaseDetail:
    """Runs one case through the whole consultation and condenses what happened."""
    terminal: AnswerEvent | AbstentionEvent | ErrorEvent | None = None
    try:
        async for event in rig.ask.execute(actor, case.question):
            if isinstance(event, AnswerEvent | AbstentionEvent | ErrorEvent):
                terminal = event
    except QuestionInvalidError:
        return CaseDetail(case, CaseResult(case.id, "rejected"))
    pack, metrics = rig.packs.last, rig.sink.last
    found = (
        supporting_found(case.supporting_texts, (item.text for item in pack.items)) if pack else 0
    )
    common: dict[str, Any] = {
        "supporting_found": found,
        "supporting_total": len(case.supporting_texts),
        "failure": metrics.failure if metrics else None,
        "claims_validated": metrics.claims_validated if metrics else 0,
        "claims_dropped": sum(metrics.claims_dropped.values()) if metrics else 0,
        "drop_reasons": dict(metrics.claims_dropped) if metrics else {},
        "tokens_in": (metrics.tokens_in or 0) if metrics else 0,
        "tokens_out": (metrics.tokens_out or 0) if metrics else 0,
        "cost_usd": metrics.cost_usd if metrics else None,
        "latency_ms": (metrics.latency_ms.get("total", 0.0)) if metrics else 0.0,
        "best_similarity": metrics.best_similarity if metrics else None,
        "embedding_model": metrics.embedding_model if metrics else None,
    }
    if isinstance(terminal, AnswerEvent):
        result = terminal.result
        by_id = {s.id: s for s in result.sources}
        cited = tuple(CitedProvision(s.version_id, s.path, s.unit_path) for s in result.sources)
        # The reviewer reads the passages the answer rests on (not everything the model was given).
        passages = tuple(
            (i.citation, i.text) for i in (pack.items if pack else ()) if i.id in by_id
        )
        answer = result.answer
        return CaseDetail(
            case,
            CaseResult(
                case.id,
                "answer",
                cited=cited,
                omitted_claims=answer.omitted_claims if answer else 0,
                redacted_kinds=_redacted(result),
                **common,
            ),
            answer_lines=_answer_lines(result, by_id),
            passages=passages,
        )
    if isinstance(terminal, AbstentionEvent):
        abstention = terminal.result.abstention
        return CaseDetail(
            case,
            CaseResult(
                case.id,
                "abstention",
                abstention_reason=abstention.reason.value if abstention else None,
                redacted_kinds=_redacted(terminal.result),
                **common,
            ),
        )
    return CaseDetail(case, CaseResult(case.id, "error", **common))


def _redacted(result: ConsultationResult) -> tuple[str, ...]:
    return tuple(r.kind.value for r in result.redactions)


def _answer_lines(result: ConsultationResult, by_id: dict[str, SourceView]) -> tuple[str, ...]:
    if result.answer is None:
        return ()
    lines: list[str] = []
    for section, claims in result.answer.sections.items():
        for claim in claims:
            cites = "; ".join(
                f"«{c.quote}» ({by_id[c.evidence_id].citation})"
                if c.quote and c.evidence_id in by_id
                else str(c.evidence_id)
                for c in claim.citations
            )
            lines.append(f"{_SECTION_TITLES[section]}: {claim.text} — {cites}")
    return tuple(lines)


class RunAnswerEvaluation:
    def __init__(
        self,
        source: GoldenCaseSource,
        rigs: RigFactory,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._source = source
        self._rigs = rigs
        self._now = now
        self._sleep = sleep

    async def execute(
        self,
        actor: Actor,
        dataset: str,
        *,
        generator: str,
        retrieval: str,
        real_model: bool,
        limit: int | None = None,
        confirm: Callable[[Sequence[EvalCase]], Awaitable[bool]] | None = None,
        pause_seconds: float = 0.0,
        give_up_after: int | None = None,
    ) -> AnswersReport:
        cases = list(self._source.load(dataset))
        if limit is not None:
            cases = cases[:limit]
        if confirm is not None and not await confirm(cases):
            raise ConfirmationDeclinedError
        details: list[CaseDetail] = []
        refused_in_a_row, stopped_because = 0, None
        for case in cases:
            if details and pause_seconds > 0:  # a free tier refuses a burst of requests
                await self._sleep(pause_seconds)
            detail = await run_case(self._rigs(case), actor, case)
            details.append(detail)
            refusal = refusal_of(detail.result, retrieval=retrieval)
            refused_in_a_row = refused_in_a_row + 1 if refusal else 0
            if give_up_after is not None and refused_in_a_row >= give_up_after:
                stopped_because = refusal
                break
        not_run = len(cases) - len(details)
        cases = cases[: len(details)]
        results = {d.result.case_id: d.result for d in details}
        approved = [c for c in cases if c.review_status == "approved"]
        return AnswersReport(
            generated_at=self._now().isoformat(timespec="seconds"),
            dataset=dataset,
            generator=generator,
            retrieval=retrieval,
            metrics=compute_metrics(cases, results, real_model=real_model),
            metrics_approved=compute_metrics(approved, results, real_model=real_model),
            approved_questions=len(approved),
            details=tuple(details),
            stopped_because=stopped_because,
            not_run=not_run,
        )


class ConfirmationDeclinedError(Exception):
    """The person did not confirm sending text to an external provider: nothing was sent."""


def outcome_counts(report: AnswersReport) -> Counter[str]:
    return Counter(d.result.outcome for d in report.details)
