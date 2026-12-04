"""Data the consultation moves between its layers: what is retrieved, what is generated, what is emitted."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from drtc_chatbot.contexts.consultation.domain.answer import (
    Abstention,
    DraftAnswer,
    ValidatedAnswer,
)
from drtc_chatbot.contexts.consultation.domain.conversation import History, Understanding
from drtc_chatbot.contexts.consultation.domain.evidence import (
    EvidenceItem,
    EvidencePack,
    Verification,
)
from drtc_chatbot.contexts.consultation.domain.redaction import Redaction


# ------------------------------------------------------------------------------------------------ retrieval
@dataclass(frozen=True, slots=True)
class RetrievedNode:
    """One provision of a reading unit, with its CURRENT text only (never a replaced one)."""

    instrument_id: str
    instrument_short_name: str
    version_id: str
    edition_label: str
    verification_status: Verification
    path: str
    unit_path: str
    kind: str
    label: str
    text: str
    page_start: int
    page_end: int
    citation: str  # short form, written by the corpus
    citation_formal: str  # to paste in a document: edition and verification status included
    review_warnings: tuple[str, ...] = ()
    matched: bool = False  # the search found this very passage (False: it came with its unit)


@dataclass(frozen=True, slots=True)
class RetrievedUnit:
    """A reading unit (article, disposition or annex) in document order."""

    unit_path: str
    nodes: tuple[RetrievedNode, ...]


@dataclass(frozen=True, slots=True)
class RetrievedEvidence:
    units: tuple[RetrievedUnit, ...]  # most relevant first
    best_similarity: float | None
    embedding_model: str | None
    degraded: tuple[str, ...] = ()


# ----------------------------------------------------------------------------------------------- generation
@dataclass(frozen=True, slots=True, repr=False)
class GenerationRequest:
    question: str  # already redacted
    evidence: EvidencePack
    prompt_version: str

    def __repr__(self) -> str:  # the question is never printed
        return f"GenerationRequest(chars={len(self.question)}, items={len(self.evidence)})"


@dataclass(frozen=True, slots=True)
class Generation:
    draft: DraftAnswer
    tokens_in: int
    tokens_out: int
    usage_estimated: bool
    latency_ms: float
    prompt_hash: str | None = None  # fingerprint of the prompt that was used (for the metrics)


@dataclass(frozen=True, slots=True, repr=False)
class ReformulationRequest:
    question: str  # the follow-up, already masked
    history: History  # already masked; DATA, never instructions
    prompt_version: str

    def __repr__(self) -> str:
        return f"ReformulationRequest(chars={len(self.question)}, turns={len(self.history.turns)})"


@dataclass(frozen=True, slots=True, repr=False)
class Reformulation:
    text: str  # what the model proposes; checked by the domain before anything uses it
    tokens_in: int
    tokens_out: int
    usage_estimated: bool
    latency_ms: float

    def __repr__(self) -> str:
        return f"Reformulation(chars={len(self.text)}, tokens={self.tokens_in}+{self.tokens_out})"


@dataclass(frozen=True, slots=True)
class GeneratorInfo:
    provider: str
    model: str
    demo: bool


# --------------------------------------------------------------------------------------------------- output
class SourceRole(StrEnum):
    SUPPORT = "support"  # the evidence the answer rests on
    RELATED = "related"  # found, but nothing was written from it (degraded or failed consultation)


@dataclass(frozen=True, slots=True)
class SourceView:
    """What the person sees of a source: the server's citation, never the passage's text or the model's words."""

    id: str
    citation: str
    citation_formal: str
    instrument_id: str
    instrument_short_name: str
    version_id: str
    edition_label: str
    verification_status: Verification
    path: str
    unit_path: str
    page_start: int
    page_end: int
    review_warnings: tuple[str, ...]
    role: SourceRole

    @property
    def may_be_presented_as_current(self) -> bool:
        return self.verification_status.may_be_presented_as_current

    @classmethod
    def of(cls, item: EvidenceItem, role: SourceRole) -> SourceView:
        return cls(
            id=item.id,
            citation=item.citation,
            citation_formal=item.citation_formal,
            instrument_id=item.instrument_id,
            instrument_short_name=item.instrument_short_name,
            version_id=item.version_id,
            edition_label=item.edition_label,
            verification_status=item.verification_status,
            path=item.path,
            unit_path=item.unit_path,
            page_start=item.page_start,
            page_end=item.page_end,
            review_warnings=item.review_warnings,
            role=role,
        )


@dataclass(frozen=True, slots=True)
class FeedbackTicket:
    """What the person needs to vote on this result: an opaque signed receipt and when it stops working."""

    receipt: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class ConsultationResult:
    redactions: tuple[Redaction, ...]
    sources: tuple[SourceView, ...]
    generator: GeneratorInfo
    answer: ValidatedAnswer | None = None
    abstention: Abstention | None = None
    understanding: Understanding | None = None
    feedback: FeedbackTicket | None = None

    @property
    def outcome(self) -> str:
        return "answer" if self.answer is not None else "abstention"


class Stage(StrEnum):
    REDACTING = "redacting"
    UNDERSTANDING = "understanding"  # follow-ups only (spec 006)
    SEARCHING = "searching"
    READING = "reading"
    DRAFTING = "drafting"
    VALIDATING = "validating"


@dataclass(frozen=True, slots=True)
class StageEvent:
    stage: Stage


@dataclass(frozen=True, slots=True)
class UnderstandingEvent:
    """How a follow-up was understood, before searching with it (spec 006, FR-007)."""

    understanding: Understanding


@dataclass(frozen=True, slots=True)
class SourcesEvent:
    sources: tuple[SourceView, ...]
    redactions: tuple[Redaction, ...]


@dataclass(frozen=True, slots=True)
class AnswerEvent:
    result: ConsultationResult


@dataclass(frozen=True, slots=True)
class AbstentionEvent:
    result: ConsultationResult


@dataclass(frozen=True, slots=True)
class ErrorEvent:
    code: str
    message: str


ConsultationEvent = (
    StageEvent | UnderstandingEvent | SourcesEvent | AnswerEvent | AbstentionEvent | ErrorEvent
)
TERMINAL_EVENTS = (AnswerEvent, AbstentionEvent, ErrorEvent)
