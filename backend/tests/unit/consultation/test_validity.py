"""The validity sentence and the evidence state are written by the server from the editions' status."""

import pytest

from drtc_chatbot.contexts.consultation.domain.evidence import Verification
from drtc_chatbot.contexts.consultation.domain.validity import (
    DISCLAIMER,
    evidence_state,
    validity_statement,
)
from tests.unit.consultation.factories import make_items

NOT_VERIFIED = [
    Verification.UNVERIFIED,
    Verification.PENDING_REVIEW,
    Verification.UNKNOWN,
    Verification.SUPERSEDED,
    Verification.REPEALED,
]


@pytest.mark.spec("005-FR-008")
@pytest.mark.parametrize("status", NOT_VERIFIED)
def test_an_edition_that_is_not_verified_is_never_described_as_in_force(
    status: Verification,
) -> None:
    sentence = validity_statement([status])

    assert (
        "no se presenta como vigente" in sentence
        or "no está vigente" in sentence
        or "sustituid" in sentence
    )
    assert "están verificadas como vigentes" not in sentence
    assert "fueron verificadas" not in sentence


@pytest.mark.spec("005-FR-008")
def test_the_unverified_corpus_says_so_in_words() -> None:
    assert validity_statement([Verification.UNVERIFIED] * 3) == (
        "Las ediciones citadas no están verificadas frente a la fuente oficial: este texto no se presenta como vigente."
    )


@pytest.mark.spec("005-FR-008")
def test_only_when_every_cited_edition_is_verified_current_the_sentence_says_so() -> None:
    assert validity_statement([Verification.VERIFIED_CURRENT] * 2) == (
        "Las ediciones citadas están verificadas como vigentes frente a la fuente oficial."
    )


@pytest.mark.spec("005-FR-008")
def test_a_mix_does_not_vouch_for_the_unverified_part() -> None:
    sentence = validity_statement([Verification.VERIFIED_CURRENT, Verification.UNVERIFIED])

    assert sentence.startswith("Solo algunas")
    assert "no se presenta como vigente" in sentence


@pytest.mark.spec("005-FR-008")
@pytest.mark.parametrize("status", [Verification.SUPERSEDED, Verification.REPEALED])
def test_a_superseded_or_repealed_edition_is_flagged_even_next_to_verified_ones(
    status: Verification,
) -> None:
    sentence = validity_statement([Verification.VERIFIED_CURRENT, status])

    assert "sustituida o derogada" in sentence


def test_without_citations_there_is_no_validity_to_state() -> None:
    assert validity_statement([]) == ""


@pytest.mark.spec("005-FR-008")
def test_the_evidence_state_counts_distinct_provisions_not_claims() -> None:
    items = make_items()
    state = evidence_state([items[0], items[0], items[1]])

    assert (state.cited, state.verified_current, state.unverified) == (2, 0, 2)
    assert state.label == "2 disposiciones citadas · 0 verificadas como vigentes"


def test_the_evidence_state_label_uses_the_singular() -> None:
    state = evidence_state([make_items()[0]])

    assert state.label == "1 disposición citada · 0 verificadas como vigentes"


def test_the_evidence_state_never_has_a_confidence_percentage() -> None:
    state = evidence_state(make_items())

    assert "%" not in state.label
    assert "confianza" not in state.label.casefold()


@pytest.mark.spec("005-FR-009")
def test_the_answer_is_declared_orientative_and_not_an_official_opinion() -> None:
    assert (
        DISCLAIMER
        == "Herramienta orientativa: no constituye opinión legal oficial de la DRTC Puno."
    )
