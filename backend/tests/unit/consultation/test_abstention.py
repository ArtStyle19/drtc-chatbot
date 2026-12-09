"""The three gates of abstention and the five causes, each with its own text."""

import pytest

from drtc_chatbot.contexts.consultation.domain.abstention import (
    ABSTENTION_MESSAGES,
    AbstentionPolicy,
    abstain,
)
from drtc_chatbot.contexts.consultation.domain.answer import AbstentionReason
from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack
from tests.unit.consultation.factories import make_pack


@pytest.mark.spec("005-FR-023")
def test_each_of_the_five_causes_has_its_own_text_in_spanish() -> None:
    messages = {reason: ABSTENTION_MESSAGES[reason] for reason in AbstentionReason}

    assert len(set(messages.values())) == 5
    assert all(len(message) > 40 for message in messages.values())
    assert abstain(AbstentionReason.OUT_OF_SCOPE).message == messages[AbstentionReason.OUT_OF_SCOPE]
    assert "Ley 27181" in messages[AbstentionReason.OUT_OF_SCOPE]


@pytest.mark.spec("005-FR-022")
def test_the_missing_information_the_model_names_travels_with_the_abstention() -> None:
    abstention = abstain(
        AbstentionReason.INSUFFICIENT_EVIDENCE, missing_information="El tipo de vehículo"
    )

    assert abstention.missing_information == "El tipo de vehículo"
    assert abstain(AbstentionReason.OUT_OF_SCOPE).missing_information is None


@pytest.mark.spec("005-FR-025")
@pytest.mark.parametrize("code", ["vector_unavailable", "vector_not_indexed"])
def test_with_the_meaning_search_degraded_nothing_is_written(code: str) -> None:
    decision = AbstentionPolicy().before_drafting(make_pack(retrieval_degraded=(code,)))

    assert decision.abstention is not None
    assert decision.abstention.reason is AbstentionReason.SEARCH_DEGRADED


@pytest.mark.spec("005-FR-022")
def test_without_any_evidence_there_is_nothing_to_write_from() -> None:
    decision = AbstentionPolicy().before_drafting(EvidencePack.create(()))

    assert decision.abstention is not None
    assert decision.abstention.reason is AbstentionReason.INSUFFICIENT_EVIDENCE


@pytest.mark.spec("005-FR-022")
def test_a_low_similarity_only_observes_until_the_gate_is_enforced() -> None:
    policy = AbstentionPolicy(min_similarity_by_model={"gemini-embedding-2": 0.7})
    pack = make_pack(best_similarity=0.6, embedding_model="gemini-embedding-2")

    decision = policy.before_drafting(pack)

    assert decision.abstention is None
    assert decision.observed_below_threshold is True


@pytest.mark.spec("005-FR-022")
def test_an_enforced_gate_abstains_below_the_threshold_of_that_embedding_model() -> None:
    policy = AbstentionPolicy(min_similarity_by_model={"gemini-embedding-2": 0.7}, enforce=True)

    below = policy.before_drafting(
        make_pack(best_similarity=0.6, embedding_model="gemini-embedding-2")
    )
    above = policy.before_drafting(
        make_pack(best_similarity=0.75, embedding_model="gemini-embedding-2")
    )

    assert below.abstention is not None
    assert below.abstention.reason is AbstentionReason.INSUFFICIENT_EVIDENCE
    assert above.abstention is None
    assert above.observed_below_threshold is False


@pytest.mark.spec("005-FR-022")
def test_a_threshold_belongs_to_one_embedding_model_another_model_has_a_different_scale() -> None:
    policy = AbstentionPolicy(min_similarity_by_model={"gemini-embedding-2": 0.7}, enforce=True)

    other_model = policy.before_drafting(
        make_pack(best_similarity=0.2, embedding_model="text-embedding-3-small")
    )
    unknown = policy.before_drafting(make_pack(best_similarity=0.2, embedding_model=None))

    assert (
        other_model.abstention is None
    )  # no threshold was calibrated for that model: it does not guess one
    assert unknown.abstention is None


def test_a_gate_with_nothing_to_compare_lets_the_consultation_go_on() -> None:
    decision = AbstentionPolicy(min_similarity_by_model={"m": 0.9}, enforce=True).before_drafting(
        make_pack()
    )

    assert decision.abstention is None
    assert decision.observed_below_threshold is False
