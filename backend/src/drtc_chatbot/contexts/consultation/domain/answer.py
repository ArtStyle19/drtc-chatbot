"""The shapes of an answer: what the model PROPOSES (a draft) and what survives validation.

A ``DraftAnswer`` is never shown. The validator turns it into a ``ValidatedAnswer`` (only the claims it could
back up) or into an ``Abstention``. A ``DroppedClaim`` records why a claim was dropped WITHOUT its text: the
reasons go to the metrics, the words never do (constitution VI).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from drtc_chatbot.contexts.consultation.domain.validity import EvidenceState
from drtc_chatbot.shared_kernel.domain import InvariantViolationError


class ClaimKind(StrEnum):
    RULE = "rule"  # what the norm says (needs a verbatim quote)
    INTERPRETATION = "interpretation"
    RECOMMENDATION = "recommendation"


class Outcome(StrEnum):
    """What the model says about the question itself."""

    ANSWER = "answer"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    OUT_OF_SCOPE = "out_of_scope"


class Section(StrEnum):
    """In the order they are shown."""

    CONCLUSION = "conclusion"
    LEGAL_BASIS = "legal_basis"
    ANALYSIS = "analysis"
    EXCEPTIONS_AND_LIMITS = "exceptions_and_limits"


class AbstentionReason(StrEnum):
    OUT_OF_SCOPE = "out_of_scope"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    UNSUPPORTED_CLAIMS = "unsupported_claims"
    SEARCH_DEGRADED = "search_degraded"
    PROVIDER_FAILED = "provider_failed"


class DropReason(StrEnum):
    UNKNOWN_EVIDENCE_ID = "unknown_evidence_id"
    NO_CITATION = "no_citation"
    QUOTE_MISSING = "quote_missing"
    QUOTE_NOT_FOUND = "quote_not_found"
    QUOTE_TOO_SHORT = "quote_too_short"
    NUMBER_NOT_GROUNDED = "number_not_grounded"
    REFERENCE_NOT_GROUNDED = "reference_not_grounded"
    VALIDITY_CLAIM = "validity_claim"


@dataclass(frozen=True, slots=True)
class Citation:
    evidence_id: str  # an id of the pack; anything else makes the claim fall
    quote: str | None  # the words the model says it copied from that item


@dataclass(frozen=True, slots=True)
class Claim:
    text: str
    kind: ClaimKind
    citations: tuple[Citation, ...]

    def __post_init__(self) -> None:
        if not self.text.strip():
            raise InvariantViolationError("A claim needs text")


@dataclass(frozen=True, slots=True)
class DraftAnswer:
    outcome: Outcome
    conclusion: tuple[Claim, ...] = ()
    legal_basis: tuple[Claim, ...] = ()
    analysis: tuple[Claim, ...] = ()
    exceptions_and_limits: tuple[Claim, ...] = ()
    missing_information: str | None = None

    def claims(self, section: Section) -> tuple[Claim, ...]:
        return getattr(self, section.value)  # type: ignore[no-any-return]


@dataclass(frozen=True, slots=True)
class ValidatedCitation:
    evidence_id: str
    quote: str | None  # already verified against the passage


@dataclass(frozen=True, slots=True)
class ValidatedClaim:
    text: str
    kind: ClaimKind
    citations: tuple[ValidatedCitation, ...]


@dataclass(frozen=True, slots=True)
class DroppedClaim:
    section: Section
    reason: DropReason


@dataclass(frozen=True, slots=True)
class ValidatedAnswer:
    sections: Mapping[
        Section, tuple[ValidatedClaim, ...]
    ]  # only sections with claims, in display order
    omitted_claims: int
    validity_statement: str
    evidence_state: EvidenceState
    disclaimer: str
    dropped: tuple[DroppedClaim, ...] = field(default=())


@dataclass(frozen=True, slots=True)
class Abstention:
    reason: AbstentionReason
    message: str
    missing_information: str | None = None
