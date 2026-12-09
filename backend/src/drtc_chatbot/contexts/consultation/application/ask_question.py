"""Use case: one question, one answer written from the norms with every claim validated, or an abstention.

Transitions (data-model.md): redact -> retrieve -> read (pack) -> gate 1 -> spending caps -> draft -> validate.
The use case is an async generator of typed events so that the JSON route can take the last one and the SSE route
can forward all of them; there is EXACTLY ONE terminal event (answer, abstention or error). Closing the generator
(a client that disconnects) cancels the call to the provider: callers must hold it with ``aclosing``.
"""

import asyncio
import time
from collections import Counter
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import dataclass, field

import structlog

from drtc_chatbot.contexts.consultation.application.dto import (
    AbstentionEvent,
    AnswerEvent,
    ConsultationEvent,
    ConsultationResult,
    ErrorEvent,
    GenerationRequest,
    GeneratorInfo,
    SourceRole,
    SourcesEvent,
    SourceView,
    Stage,
    StageEvent,
)
from drtc_chatbot.contexts.consultation.application.evidence_pack import EvidencePackBuilder
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits
from drtc_chatbot.contexts.consultation.application.metrics import ConsultationMetrics
from drtc_chatbot.contexts.consultation.application.ports import (
    AnswerGenerator,
    EvidenceRetriever,
    MetricsSink,
)
from drtc_chatbot.contexts.consultation.domain.abstention import AbstentionPolicy, abstain
from drtc_chatbot.contexts.consultation.domain.answer import Abstention, AbstentionReason
from drtc_chatbot.contexts.consultation.domain.errors import (
    ConsultationBusyError,
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack
from drtc_chatbot.contexts.consultation.domain.pricing import (
    estimate_cost,
    estimate_tokens,
    worst_case_cost,
)
from drtc_chatbot.contexts.consultation.domain.question import Question
from drtc_chatbot.contexts.consultation.domain.validator import CitationValidator
from drtc_chatbot.shared_kernel.application import Actor

logger = structlog.get_logger(__name__)

PROMPT_VERSION = "answer.v1"
_PROMPT_OVERHEAD_CHARS = 6_000  # instructions and schema that travel with the evidence
_NONE = GeneratorInfo(provider="none", model="", demo=False)
# What the person is shown as "found": the passages the search matched (not the context read around them),
# and not more than a person can look at. The answer, when there is one, lists exactly what it cites.
MAX_FOUND_SOURCES = 8
_UNEXPECTED = "Ocurrió un error inesperado al preparar la respuesta. Inténtelo de nuevo."


@dataclass(frozen=True, slots=True)
class AskSettings:
    max_units: int = 6
    max_output_tokens: int = 16_000
    answer_timeout_seconds: float = 40.0
    total_timeout_seconds: float = 60.0


@dataclass(slots=True)
class _Run:
    """What is measured while one consultation runs (numbers and codes only)."""

    question_chars: int = 0
    redactions: dict[str, int] = field(default_factory=dict)
    stage_ms: dict[str, float] = field(default_factory=dict)
    failure: GenerationFailure | None = None
    gate1_observed: bool = False
    pack: EvidencePack | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    usage_estimated: bool | None = None
    cost_usd: float | None = None
    prompt_hash: str | None = None
    claims_validated: int = 0
    claims_dropped: Counter[str] = field(default_factory=Counter)
    omitted_claims: int = 0


class AskQuestion:
    def __init__(
        self,
        *,
        retriever: EvidenceRetriever,
        generator: AnswerGenerator | None,
        limits: ConsultationLimits,
        policy: AbstentionPolicy,
        pack_builder: EvidencePackBuilder,
        validator: CitationValidator | None = None,
        metrics: MetricsSink | None = None,
        settings: AskSettings = AskSettings(),
        timer: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._retriever = retriever
        self._generator = generator
        self._limits = limits
        self._policy = policy
        self._pack_builder = pack_builder
        self._validator = validator or CitationValidator()
        self._metrics = metrics
        self._settings = settings
        self._timer = timer

    @property
    def generator_info(self) -> GeneratorInfo:
        g = self._generator
        return _NONE if g is None else GeneratorInfo(g.provider, g.model, g.demo)

    def prepare(self, actor: Actor, raw_question: str) -> Question:
        """Everything that must be refused BEFORE a response starts: an invalid question and the limits.

        A stream cannot turn an error into an HTTP status once it is open, so the routes call this first and let
        the usual handlers answer 422 or 429.
        """
        question = Question.create(raw_question)
        # Capacity first: a refusal because the service is busy must not use up the person's rate.
        self._limits.ensure_capacity()
        self._limits.admit(actor.actor_id)
        return question

    async def execute(self, actor: Actor, raw_question: str) -> AsyncGenerator[ConsultationEvent]:
        """``prepare`` and ``run`` in one: the question and the limits raise on the first iteration."""
        question = self.prepare(actor, raw_question)
        async for event in self.run(actor, question):
            yield event

    async def run(self, actor: Actor, question: Question) -> AsyncGenerator[ConsultationEvent]:
        run = _Run(
            question_chars=len(question.text),
            redactions={r.kind.value: r.count for r in question.redactions},
        )
        started = self._timer()
        try:
            with self._limits.slot():
                try:
                    async for event in self._run(actor, question, run, started):
                        yield event
                except Exception as error:
                    # Only the TYPE is logged: an SDK or validation error may repeat the question.
                    logger.error("consultation_failed", error_type=type(error).__name__)
                    self._record(run, started, outcome="error")
                    yield ErrorEvent("internal_error", _UNEXPECTED)
        except ConsultationBusyError as busy:
            # Another consultation took the last slot between prepare and run: the stream says so.
            yield ErrorEvent(busy.code, busy.message)

    # ----------------------------------------------------------------------------------------- the flow
    async def _run(
        self, actor: Actor, question: Question, run: _Run, started: float
    ) -> AsyncIterator[ConsultationEvent]:
        yield StageEvent(Stage.REDACTING)
        yield StageEvent(Stage.SEARCHING)
        mark = self._timer()
        retrieved = await self._retriever.retrieve(
            actor, question.redacted, max_units=self._settings.max_units
        )
        run.stage_ms["retrieve"] = self._since(mark)

        yield StageEvent(Stage.READING)
        mark = self._timer()
        pack = self._pack_builder.build(retrieved)
        run.pack = pack
        run.stage_ms["evidence"] = self._since(mark)

        decision = self._policy.before_drafting(pack)
        run.gate1_observed = decision.observed_below_threshold
        related = (
            decision.abstention is not None
            and decision.abstention.reason is AbstentionReason.SEARCH_DEGRADED
        )
        yield SourcesEvent(
            self._sources(pack, SourceRole.RELATED if related else SourceRole.SUPPORT),
            question.redactions,
        )
        if decision.abstention is not None:
            yield self._abstention(
                question, run, started, decision.abstention, pack, related=related
            )
            return

        generator = self._generator
        if generator is None:
            run.failure = GenerationFailure.NOT_CONFIGURED
            yield self._provider_failed(question, run, started, pack)
            return
        request = GenerationRequest(question.redacted, pack, PROMPT_VERSION)
        if generator.external and not self._within_cost_cap(question, pack, generator):
            run.failure = GenerationFailure.COST_CAP
            yield self._provider_failed(question, run, started, pack)
            return
        remaining = self._settings.total_timeout_seconds - (self._timer() - started)
        if remaining <= 0:
            run.failure = GenerationFailure.TIME_BUDGET
            yield self._provider_failed(question, run, started, pack)
            return

        yield StageEvent(Stage.DRAFTING)
        mark = self._timer()
        try:
            async with asyncio.timeout(min(self._settings.answer_timeout_seconds, remaining)):
                generation = await generator.generate(request)
        except GenerationUnavailableError as error:
            run.failure = error.failure
            yield self._provider_failed(question, run, started, pack)
            return
        except TimeoutError:
            run.failure = GenerationFailure.TIMEOUT
            yield self._provider_failed(question, run, started, pack)
            return
        run.stage_ms["draft"] = self._since(mark)
        run.tokens_in, run.tokens_out = generation.tokens_in, generation.tokens_out
        run.usage_estimated, run.prompt_hash = generation.usage_estimated, generation.prompt_hash
        run.cost_usd = (
            estimate_cost(generation.tokens_in, generation.tokens_out, generator.model)
            if generator.external
            else 0.0
        )
        self._limits.record_spend(run.cost_usd)

        yield StageEvent(Stage.VALIDATING)
        mark = self._timer()
        validation = self._validator.validate(generation.draft, pack)
        run.stage_ms["validate"] = self._since(mark)
        run.claims_validated = validation.claims_validated
        run.claims_dropped.update(d.reason.value for d in validation.dropped)
        if validation.abstention_reason is not None or validation.answer is None:
            reason = validation.abstention_reason or AbstentionReason.UNSUPPORTED_CLAIMS
            missing = (
                generation.draft.missing_information
                if reason is AbstentionReason.INSUFFICIENT_EVIDENCE
                else None
            )
            yield self._abstention(
                question, run, started, abstain(reason, missing_information=missing), pack
            )
            return
        run.omitted_claims = validation.answer.omitted_claims
        cited = {
            c.evidence_id
            for claims in validation.answer.sections.values()
            for claim in claims
            for c in claim.citations
        }
        sources = tuple(
            SourceView.of(item, SourceRole.SUPPORT) for item in pack.items if item.id in cited
        )
        self._record(run, started, outcome="answer")
        yield AnswerEvent(
            ConsultationResult(
                question.redactions, sources, self.generator_info, answer=validation.answer
            )
        )

    # --------------------------------------------------------------------------------------- terminal
    def _abstention(
        self,
        question: Question,
        run: _Run,
        started: float,
        abstention: Abstention,
        pack: EvidencePack,
        *,
        related: bool = False,
    ) -> ConsultationEvent:
        sources = self._sources(pack, SourceRole.RELATED) if related else ()
        self._record(run, started, outcome="abstention", reason=abstention.reason)
        return AbstentionEvent(
            ConsultationResult(
                question.redactions, sources, self.generator_info, abstention=abstention
            )
        )

    def _provider_failed(
        self, question: Question, run: _Run, started: float, pack: EvidencePack
    ) -> ConsultationEvent:
        return self._abstention(
            question, run, started, abstain(AbstentionReason.PROVIDER_FAILED), pack, related=True
        )

    # ------------------------------------------------------------------------------------------ helpers
    def _within_cost_cap(
        self, question: Question, pack: EvidencePack, generator: AnswerGenerator
    ) -> bool:
        characters = (
            len(question.redacted) + sum(len(i.text) for i in pack.items) + _PROMPT_OVERHEAD_CHARS
        )
        worst = worst_case_cost(
            estimate_tokens(characters), self._settings.max_output_tokens, generator.model
        )
        return self._limits.cost_allowed(worst)

    @staticmethod
    def _sources(pack: EvidencePack, role: SourceRole) -> tuple[SourceView, ...]:
        found = [item for item in pack.items if item.matched] or list(pack.items)
        return tuple(SourceView.of(item, role) for item in found[:MAX_FOUND_SOURCES])

    def _since(self, mark: float) -> float:
        return round((self._timer() - mark) * 1000, 1)

    def _record(
        self, run: _Run, started: float, *, outcome: str, reason: AbstentionReason | None = None
    ) -> None:
        if self._metrics is None:
            return
        pack, info = run.pack, self.generator_info
        run.stage_ms["total"] = self._since(started)
        self._metrics.record(
            ConsultationMetrics(
                outcome=outcome,
                abstention_reason=reason.value if reason else None,
                failure=run.failure.value if run.failure else None,
                provider=info.provider,
                model=info.model,
                prompt_version=PROMPT_VERSION,
                prompt_hash=run.prompt_hash,
                evidence_hash=pack.content_hash if pack else None,
                evidence_items=len(pack) if pack else 0,
                omitted_by_budget=pack.omitted_by_budget if pack else 0,
                best_similarity=pack.best_similarity if pack else None,
                embedding_model=pack.embedding_model if pack else None,
                redactions=run.redactions,
                claims_validated=run.claims_validated,
                claims_dropped=dict(run.claims_dropped),
                omitted_claims=run.omitted_claims,
                tokens_in=run.tokens_in,
                tokens_out=run.tokens_out,
                usage_estimated=run.usage_estimated,
                cost_usd=run.cost_usd,
                latency_ms=run.stage_ms,
                question_chars=run.question_chars,
                degraded=pack.retrieval_degraded if pack else (),
                gate1_observed=run.gate1_observed,
            )
        )
