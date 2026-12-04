"""Use case: one question, one answer written from the norms with every claim validated, or an abstention.

Transitions (data-model.md): redact -> [understand, follow-ups only: spec 006] -> retrieve -> read (pack) -> gate 1 ->
spending caps -> draft -> validate. A follow-up is rewritten to stand on its own BEFORE searching; from there on the
flow is that of spec 005: the writer receives the complete question and the new evidence, never the conversation.
The use case is an async generator of typed events so that the JSON route can take the last one and the SSE route
can forward all of them; there is EXACTLY ONE terminal event (answer, abstention or error). Closing the generator
(a client that disconnects) cancels the call to the provider: callers must hold it with ``aclosing``.
"""

import asyncio
import time
import uuid
from collections import Counter
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

import structlog

from drtc_chatbot.contexts.consultation.application.dto import (
    AbstentionEvent,
    AnswerEvent,
    ConsultationEvent,
    ConsultationResult,
    ErrorEvent,
    FeedbackTicket,
    GenerationRequest,
    GeneratorInfo,
    ReformulationRequest,
    SourceRole,
    SourcesEvent,
    SourceView,
    Stage,
    StageEvent,
    UnderstandingEvent,
)
from drtc_chatbot.contexts.consultation.application.evidence_pack import EvidencePackBuilder
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits
from drtc_chatbot.contexts.consultation.application.metrics import ConsultationMetrics
from drtc_chatbot.contexts.consultation.application.ports import (
    AnswerGenerator,
    EvidenceRetriever,
    MetricsSink,
    QueryAnalyzer,
)
from drtc_chatbot.contexts.consultation.domain.abstention import AbstentionPolicy, abstain
from drtc_chatbot.contexts.consultation.domain.answer import (
    Abstention,
    AbstentionReason,
    ValidatedAnswer,
)
from drtc_chatbot.contexts.consultation.domain.conversation import (
    History,
    Understanding,
    UnderstandingCause,
    UnderstandingMode,
)
from drtc_chatbot.contexts.consultation.domain.errors import (
    ConsultationBusyError,
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack
from drtc_chatbot.contexts.consultation.domain.feedback import (
    RECEIPT_LIFETIME,
    FeedbackReceipts,
    ReceiptData,
    ResultKind,
)
from drtc_chatbot.contexts.consultation.domain.pricing import (
    estimate_cost,
    estimate_tokens,
    worst_case_cost,
)
from drtc_chatbot.contexts.consultation.domain.question import Question
from drtc_chatbot.contexts.consultation.domain.reformulation import (
    check_reformulation,
    combined_question,
)
from drtc_chatbot.contexts.consultation.domain.validator import CitationValidator
from drtc_chatbot.shared_kernel.application import Actor

logger = structlog.get_logger(__name__)

PROMPT_VERSION = "answer.v1"
REFORMULATION_PROMPT_VERSION = "reformulate.v1"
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
    reformulation_timeout_seconds: float = 6.0
    reformulation_max_output_tokens: int = 1_000


@dataclass(frozen=True, slots=True, repr=False)
class PreparedConsultation:
    """A question and its conversation that passed every check made BEFORE a response starts."""

    question: Question
    history: History = field(default_factory=History)
    standalone: bool = (
        False  # the person corrected how the follow-up was understood: use it as written
    )

    def __repr__(self) -> str:
        return f"PreparedConsultation({self.question!r}, {self.history!r}, standalone={self.standalone})"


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
    understanding: Understanding | None = None
    history_turns: int = 0
    reformulation_failure: GenerationFailure | None = None
    reformulation_tokens: tuple[int, int] | None = None
    reformulation_cost_usd: float | None = None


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
        analyzer: QueryAnalyzer | None = None,
        receipts: FeedbackReceipts | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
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
        self._analyzer = analyzer
        self._receipts = receipts
        self._now = now

    @property
    def generator_info(self) -> GeneratorInfo:
        g = self._generator
        return _NONE if g is None else GeneratorInfo(g.provider, g.model, g.demo)

    def prepare(
        self,
        actor: Actor,
        raw_question: str,
        *,
        history: Sequence[tuple[str, str | None]] = (),
        standalone: bool = False,
    ) -> PreparedConsultation:
        """Everything that must be refused BEFORE a response starts: an invalid question or conversation, and
        the limits.

        A stream cannot turn an error into an HTTP status once it is open, so the routes call this first and let
        the usual handlers answer 422 or 429. What is invalid is refused before counting against the rate.
        """
        question = Question.create(raw_question)
        conversation = History.create(history)
        # Capacity first: a refusal because the service is busy must not use up the person's rate.
        self._limits.ensure_capacity()
        self._limits.admit(actor.actor_id)
        return PreparedConsultation(question, conversation, standalone)

    async def execute(
        self,
        actor: Actor,
        raw_question: str,
        *,
        history: Sequence[tuple[str, str | None]] = (),
        standalone: bool = False,
    ) -> AsyncGenerator[ConsultationEvent]:
        """``prepare`` and ``run`` in one: the question and the limits raise on the first iteration."""
        prepared = self.prepare(actor, raw_question, history=history, standalone=standalone)
        async for event in self.run(actor, prepared):
            yield event

    async def run(
        self, actor: Actor, prepared: PreparedConsultation
    ) -> AsyncGenerator[ConsultationEvent]:
        question = prepared.question
        redactions: Counter[str] = Counter({r.kind.value: r.count for r in question.redactions})
        for again in prepared.history.redactions:
            redactions[again.kind.value] += again.count
        run = _Run(
            question_chars=len(question.text),
            redactions=dict(redactions),
            history_turns=len(prepared.history.turns),
        )
        started = self._timer()
        try:
            with self._limits.slot():
                try:
                    async for event in self._run(actor, prepared, run, started):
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
        self, actor: Actor, prepared: PreparedConsultation, run: _Run, started: float
    ) -> AsyncIterator[ConsultationEvent]:
        question, history = prepared.question, prepared.history
        yield StageEvent(Stage.REDACTING)
        if history.empty:
            understanding = Understanding(
                question.redacted, question.redacted, UnderstandingMode.ORIGINAL, follow_up=False
            )
        elif prepared.standalone:
            understanding = Understanding(
                question.redacted, question.redacted, UnderstandingMode.CORRECTED, follow_up=True
            )
        else:
            yield StageEvent(Stage.UNDERSTANDING)
            understanding = await self._understand(question, history, run)
        run.understanding = understanding
        if understanding.follow_up:
            yield UnderstandingEvent(understanding)
        asked = understanding.used  # what is searched and written from, from here on

        yield StageEvent(Stage.SEARCHING)
        mark = self._timer()
        retrieved = await self._retriever.retrieve(actor, asked, max_units=self._settings.max_units)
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
        request = GenerationRequest(asked, pack, PROMPT_VERSION)
        if generator.external and not self._within_cost_cap(asked, pack, generator, run):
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
                question.redactions,
                sources,
                self.generator_info,
                answer=validation.answer,
                understanding=understanding,
                feedback=self._ticket(run, answer=validation.answer),
            )
        )

    # ------------------------------------------------------------------------------ understanding
    async def _understand(self, question: Question, history: History, run: _Run) -> Understanding:
        """Rewrites the follow-up to stand on its own; when that cannot be used, the two questions together."""

        def combined(cause: UnderstandingCause) -> Understanding:
            return Understanding(
                question.redacted,
                combined_question(question.redacted, history),
                UnderstandingMode.COMBINED,
                follow_up=True,
                cause=cause,
            )

        analyzer = self._analyzer
        if analyzer is None:
            return combined(UnderstandingCause.NOT_CONFIGURED)
        mark = self._timer()
        failure: GenerationFailure | None = None
        try:
            async with asyncio.timeout(self._settings.reformulation_timeout_seconds):
                proposal = await analyzer.reformulate(
                    ReformulationRequest(question.redacted, history, REFORMULATION_PROMPT_VERSION)
                )
        except GenerationUnavailableError as error:
            failure = error.failure
        except TimeoutError:
            failure = GenerationFailure.TIMEOUT
        run.stage_ms["understand"] = self._since(mark)
        if failure is not None:
            run.reformulation_failure = failure
            return combined(
                UnderstandingCause.TIMEOUT
                if failure is GenerationFailure.TIMEOUT
                else UnderstandingCause.FAILED
            )
        run.reformulation_tokens = (proposal.tokens_in, proposal.tokens_out)
        run.reformulation_cost_usd = (
            estimate_cost(proposal.tokens_in, proposal.tokens_out, analyzer.model)
            if analyzer.external
            else 0.0
        )
        self._limits.record_spend(run.reformulation_cost_usd)
        verdict = check_reformulation(proposal.text, question.redacted, history)
        if verdict.text is None:
            assert verdict.cause is not None  # noqa: S101 - a refused rewrite always says why
            return combined(verdict.cause)
        if verdict.unchanged:
            return Understanding(
                question.redacted, question.redacted, UnderstandingMode.ORIGINAL, follow_up=True
            )
        return Understanding(
            question.redacted, verdict.text, UnderstandingMode.REFORMULATED, follow_up=True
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
                question.redactions,
                sources,
                self.generator_info,
                abstention=abstention,
                understanding=run.understanding,
                feedback=self._ticket(run, abstention=abstention),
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
        self, asked: str, pack: EvidencePack, generator: AnswerGenerator, run: _Run
    ) -> bool:
        """The answer's worst case plus what the rewrite already cost must fit in the per-question cap."""
        characters = len(asked) + sum(len(i.text) for i in pack.items) + _PROMPT_OVERHEAD_CHARS
        worst = worst_case_cost(
            estimate_tokens(characters), self._settings.max_output_tokens, generator.model
        )
        if worst is not None and run.reformulation_cost_usd is not None:
            worst += run.reformulation_cost_usd
        return self._limits.cost_allowed(worst)

    def _ticket(
        self,
        run: _Run,
        *,
        answer: ValidatedAnswer | None = None,
        abstention: Abstention | None = None,
    ) -> FeedbackTicket | None:
        """The signed receipt a vote comes back with (spec 006): codes and numbers only."""
        if self._receipts is None:
            return None
        issued = self._now()
        info = self.generator_info
        understanding = run.understanding
        shown = sum(len(claims) for claims in answer.sections.values()) if answer else 0
        dropped = answer.omitted_claims if answer else 0
        if answer is None:
            kind = ResultKind.ABSTENTION
        else:
            kind = ResultKind.PARTIAL if dropped else ResultKind.ANSWER
        data = ReceiptData(
            id=uuid.uuid4().hex,
            issued_at=issued,
            expires_at=issued + RECEIPT_LIFETIME,
            outcome=kind,
            abstention_reason=abstention.reason.value if abstention else None,
            provider=info.provider,
            model=info.model,
            prompt_version=PROMPT_VERSION,
            claims_shown=shown,
            claims_dropped=dropped,
            follow_up=understanding.follow_up if understanding else False,
            understanding=understanding.mode if understanding else UnderstandingMode.ORIGINAL,
        )
        return FeedbackTicket(self._receipts.issue(data), data.expires_at)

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
                follow_up=run.understanding.follow_up if run.understanding else False,
                history_turns=run.history_turns,
                understanding=run.understanding.mode.value if run.understanding else None,
                understanding_cause=(
                    run.understanding.cause.value
                    if run.understanding and run.understanding.cause
                    else None
                ),
                reformulation_failure=(
                    run.reformulation_failure.value if run.reformulation_failure else None
                ),
                reformulation_tokens_in=(
                    run.reformulation_tokens[0] if run.reformulation_tokens else None
                ),
                reformulation_tokens_out=(
                    run.reformulation_tokens[1] if run.reformulation_tokens else None
                ),
                reformulation_cost_usd=run.reformulation_cost_usd,
            )
        )
