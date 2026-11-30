"""The shapes of an answer: what the model proposes, what survives validation, and abstentions."""

import dataclasses

import pytest

from drtc_chatbot.contexts.consultation.domain.answer import (
    Abstention,
    AbstentionReason,
    Citation,
    Claim,
    ClaimKind,
    DraftAnswer,
    DropReason,
    Outcome,
    Section,
)
from drtc_chatbot.shared_kernel.domain import InvariantViolationError


def claim(
    text: str = "Una afirmación.", kind: ClaimKind = ClaimKind.RULE, *citations: Citation
) -> Claim:
    return Claim(
        text=text,
        kind=kind,
        citations=citations or (Citation("E1", "una frase literal de seis palabras"),),
    )


@pytest.mark.spec("005-FR-003")
def test_a_claim_is_a_norm_an_interpretation_or_a_recommendation() -> None:
    assert {kind.value for kind in ClaimKind} == {"rule", "interpretation", "recommendation"}


def test_the_four_sections_in_the_order_they_are_shown() -> None:
    assert [section.value for section in Section] == [
        "conclusion",
        "legal_basis",
        "analysis",
        "exceptions_and_limits",
    ]


def test_a_claim_needs_text_and_a_draft_is_immutable() -> None:
    with pytest.raises(InvariantViolationError):
        Claim(text="   ", kind=ClaimKind.RULE, citations=())
    draft = DraftAnswer(outcome=Outcome.ANSWER, conclusion=(claim(),))
    with pytest.raises(dataclasses.FrozenInstanceError):
        draft.outcome = Outcome.OUT_OF_SCOPE  # type: ignore[misc]


def test_the_claims_of_a_draft_are_listed_by_section() -> None:
    first, second = claim("Primera."), claim("Segunda.", ClaimKind.INTERPRETATION)
    draft = DraftAnswer(outcome=Outcome.ANSWER, conclusion=(first,), analysis=(second,))

    assert draft.claims(Section.CONCLUSION) == (first,)
    assert draft.claims(Section.ANALYSIS) == (second,)
    assert draft.claims(Section.LEGAL_BASIS) == ()
    assert draft.claims(Section.EXCEPTIONS_AND_LIMITS) == ()


def test_the_outcomes_the_model_can_declare() -> None:
    assert {outcome.value for outcome in Outcome} == {
        "answer",
        "insufficient_evidence",
        "out_of_scope",
    }


@pytest.mark.spec("005-FR-023")
def test_the_five_causes_of_an_abstention_exist() -> None:
    assert {reason.value for reason in AbstentionReason} == {
        "out_of_scope",
        "insufficient_evidence",
        "unsupported_claims",
        "search_degraded",
        "provider_failed",
    }


def test_the_reasons_for_dropping_a_claim_never_carry_its_text() -> None:
    assert {reason.value for reason in DropReason} == {
        "unknown_evidence_id",
        "no_citation",
        "quote_missing",
        "quote_not_found",
        "quote_too_short",
        "number_not_grounded",
        "reference_not_grounded",
        "validity_claim",
    }


def test_an_abstention_can_carry_what_information_would_be_missing() -> None:
    abstention = Abstention(
        AbstentionReason.INSUFFICIENT_EVIDENCE,
        "No hay base.",
        missing_information="El tipo de vehículo",
    )

    assert abstention.missing_information == "El tipo de vehículo"
