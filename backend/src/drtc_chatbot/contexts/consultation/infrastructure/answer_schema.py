"""The JSON the answer model must return, as a STRICT schema (spec 005, research R2).

Strict structured outputs need every field required, no extra properties, few levels and no ``minLength`` /
``maxLength``: so this models only the SHAPE. What the words mean (identifiers that exist, quotes that are verbatim,
figures that appear in the passage) is the domain's job: the schema never decides what is true.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from drtc_chatbot.contexts.consultation.domain.answer import (
    Citation,
    Claim,
    ClaimKind,
    DraftAnswer,
    Outcome,
)
from drtc_chatbot.shared_kernel.domain import InvariantViolationError


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CitationSchema(_Strict):
    evidence_id: str
    quote: str | None


class ClaimSchema(_Strict):
    text: str
    kind: Literal["rule", "interpretation", "recommendation"]
    citations: list[CitationSchema]


class AnswerSchema(_Strict):
    outcome: Literal["answer", "insufficient_evidence", "out_of_scope"]
    conclusion: list[ClaimSchema]
    legal_basis: list[ClaimSchema]
    analysis: list[ClaimSchema]
    exceptions_and_limits: list[ClaimSchema]
    missing_information: str | None

    def to_draft(self) -> DraftAnswer:
        """The domain's draft. A claim without text is not a valid shape: the caller treats it as invalid."""

        def claims(items: list[ClaimSchema]) -> tuple[Claim, ...]:
            return tuple(
                Claim(
                    text=claim.text,
                    kind=ClaimKind(claim.kind),
                    citations=tuple(Citation(c.evidence_id, c.quote) for c in claim.citations),
                )
                for claim in items
            )

        return DraftAnswer(
            outcome=Outcome(self.outcome),
            conclusion=claims(self.conclusion),
            legal_basis=claims(self.legal_basis),
            analysis=claims(self.analysis),
            exceptions_and_limits=claims(self.exceptions_and_limits),
            missing_information=(self.missing_information or "").strip() or None,
        )


def parse_draft(raw: str) -> DraftAnswer:
    """For providers whose answer comes as text: validates the shape and returns the domain draft."""
    try:
        return AnswerSchema.model_validate_json(raw).to_draft()
    except ValidationError, InvariantViolationError:
        raise ValueError("The answer does not follow the schema") from None
