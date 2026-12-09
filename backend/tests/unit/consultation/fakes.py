"""Scripted ports for the use-case tests: spies that remember what they were given."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion, AskSettings
from drtc_chatbot.contexts.consultation.application.dto import (
    ConsultationEvent,
    Generation,
    GenerationRequest,
    Reformulation,
    ReformulationRequest,
    RetrievedEvidence,
    RetrievedNode,
    RetrievedUnit,
)
from drtc_chatbot.contexts.consultation.application.evidence_pack import EvidencePackBuilder
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.contexts.consultation.application.metrics import ConsultationMetrics
from drtc_chatbot.contexts.consultation.domain.abstention import AbstentionPolicy
from drtc_chatbot.contexts.consultation.domain.answer import DraftAnswer
from drtc_chatbot.contexts.consultation.domain.evidence import Verification
from drtc_chatbot.contexts.consultation.domain.feedback import FeedbackReceipts
from drtc_chatbot.shared_kernel.application import Actor, ActorKind
from tests.unit.consultation.factories import RENAT_70, TUO_218_2

ACTOR = Actor("anonymous:test", ActorKind.ANONYMOUS)
NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
RECEIPTS = FeedbackReceipts(b"t" * 32)


def retrieved_node(
    path: str,
    text: str,
    *,
    instrument: str = "ds-017-2009-mtc",
    matched: bool = True,
    status: Verification = Verification.UNVERIFIED,
) -> RetrievedNode:
    return RetrievedNode(
        instrument_id=instrument,
        instrument_short_name=instrument.upper(),
        version_id=f"{instrument}@2021",
        edition_label="Edición de prueba",
        verification_status=status,
        path=path,
        unit_path=path.split("/")[0],
        kind="article",
        label=path,
        text=text,
        page_start=3,
        page_end=3,
        citation=f"{instrument}, {path}",
        citation_formal=f"{instrument}, {path}. Edición de prueba (edición no verificada).",
        matched=matched,
    )


def default_evidence(
    *, degraded: tuple[str, ...] = (), similarity: float | None = 0.8
) -> RetrievedEvidence:
    units = (
        RetrievedUnit("articulo:70", (retrieved_node("articulo:70", RENAT_70),)),
        RetrievedUnit(
            "articulo:218",
            (retrieved_node("articulo:218/numeral:218.2", TUO_218_2, instrument="tuo-ley-27444"),),
        ),
    )
    return RetrievedEvidence(units, similarity, "gemini-embedding-2", degraded)


@dataclass
class SpyRetriever:
    evidence: RetrievedEvidence = field(default_factory=default_evidence)
    received: list[str] = field(default_factory=list)
    error: Exception | None = None

    async def retrieve(self, actor: Actor, question: str, *, max_units: int) -> RetrievedEvidence:
        self.received.append(question)
        if self.error is not None:
            raise self.error
        return self.evidence


@dataclass
class SpyGenerator:
    draft: DraftAnswer | None = None
    error: Exception | None = None
    delay: float = 0.0
    external: bool = False
    demo: bool = False
    provider: str = "fake"
    model: str = "fake"
    data_notice: str | None = None
    received: list[GenerationRequest] = field(default_factory=list)
    cancelled: bool = False

    async def generate(self, request: GenerationRequest) -> Generation:
        import asyncio

        self.received.append(request)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        if self.error is not None:
            raise self.error
        assert self.draft is not None
        return Generation(
            self.draft,
            tokens_in=1000,
            tokens_out=200,
            usage_estimated=False,
            latency_ms=5.0,
            prompt_hash="abc",
        )


@dataclass
class SpyAnalyzer:
    """Proposes a fixed rewrite (or fails) and remembers what it was given."""

    text: str | None = None
    error: Exception | None = None
    delay: float = 0.0
    external: bool = False
    provider: str = "fake"
    model: str = "fake-analyzer"
    data_notice: str | None = None
    received: list[ReformulationRequest] = field(default_factory=list)

    async def reformulate(self, request: ReformulationRequest) -> Reformulation:
        import asyncio

        self.received.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return Reformulation(
            self.text if self.text is not None else request.question,
            tokens_in=300,
            tokens_out=40,
            usage_estimated=False,
            latency_ms=3.0,
        )


@dataclass
class MemorySink:
    records: list[ConsultationMetrics] = field(default_factory=list)

    def record(self, metrics: ConsultationMetrics) -> None:
        self.records.append(metrics)


class Ticker:
    """A clock that advances by hand."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def build(
    retriever: SpyRetriever,
    generator: SpyGenerator | None,
    *,
    sink: MemorySink | None = None,
    policy: AbstentionPolicy | None = None,
    limits: ConsultationLimits | None = None,
    settings: AskSettings = AskSettings(),
    timer: Ticker | None = None,
    analyzer: object | None = None,
    receipts: FeedbackReceipts | None = RECEIPTS,
) -> AskQuestion:
    clock = timer or Ticker()
    guard = limits or ConsultationLimits(
        LimitSettings(4, 100, 1000, 0.10, 5.0), monotonic=clock, today=lambda: "2026-11-30"
    )
    return AskQuestion(
        retriever=retriever,
        generator=generator,
        limits=guard,
        policy=policy or AbstentionPolicy(),
        pack_builder=EvidencePackBuilder(max_chars=24_000),
        metrics=sink,
        settings=settings,
        timer=clock,
        analyzer=analyzer,  # type: ignore[arg-type]
        receipts=receipts,
        now=lambda: NOW,
    )


async def collect(
    use_case: AskQuestion,
    question: str,
    *,
    history: list[tuple[str, str | None]] | None = None,
    standalone: bool = False,
) -> list[ConsultationEvent]:
    return [
        event
        async for event in use_case.execute(
            ACTOR, question, history=history or [], standalone=standalone
        )
    ]
