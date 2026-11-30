"""The evidence the model reads: ids made by the server, an immutable pack and its fingerprint."""

import dataclasses

import pytest

from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack, Verification
from drtc_chatbot.shared_kernel.domain import InvariantViolationError
from tests.unit.consultation.factories import RENAT_70, item, make_items, make_pack


@pytest.mark.spec("005-FR-006")
def test_ids_are_e1_to_en_in_order_and_the_pack_finds_each_item() -> None:
    pack = make_pack()

    assert [i.id for i in pack.items] == ["E1", "E2", "E3"]
    assert pack.get("E2") is pack.items[1]
    assert pack.get("E9") is None
    assert pack.get("e1") is None  # an id the model writes differently is not an id
    assert len(pack) == 3


@pytest.mark.spec("005-FR-006")
def test_ids_that_are_not_the_expected_sequence_are_refused() -> None:
    first, second, third = make_items()

    with pytest.raises(InvariantViolationError):
        EvidencePack.create((first, third))  # E1, E3: not the sequence the server assigns
    with pytest.raises(InvariantViolationError):
        EvidencePack.create((second, first))


def test_an_item_with_a_malformed_id_or_no_text_is_refused() -> None:
    with pytest.raises(InvariantViolationError):
        item(1, RENAT_70, citation="c").__class__(
            **{**dataclasses.asdict(item(1, RENAT_70, citation="c")), "id": "X1"}
        )
    with pytest.raises(InvariantViolationError):
        item(1, "   ", citation="c")


@pytest.mark.spec("005-FR-013")
def test_the_pack_is_immutable() -> None:
    pack = make_pack()

    with pytest.raises(dataclasses.FrozenInstanceError):
        pack.items = ()  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        pack.items[0].text = "otro"  # type: ignore[misc]
    assert isinstance(pack.items, tuple)


@pytest.mark.spec("005-FR-013")
def test_the_fingerprint_is_stable_and_changes_when_a_text_a_path_or_an_edition_changes() -> None:
    assert make_pack().content_hash == make_pack().content_hash
    assert len(make_pack().content_hash) == 64

    changed_text = EvidencePack.create(
        (item(1, RENAT_70 + " Y más.", citation="x"), *make_items()[1:]),
    )
    changed_path = EvidencePack.create(
        (item(1, RENAT_70, citation="x", path="articulo:71"), *make_items()[1:]),
    )
    assert changed_text.content_hash != make_pack().content_hash
    assert changed_path.content_hash != make_pack().content_hash


def test_the_fingerprint_ignores_what_does_not_change_what_the_model_reads() -> None:
    """The retrieval score and the budget notes do not alter the passages: same evidence, same hash."""
    assert (
        make_pack(best_similarity=0.9).content_hash == make_pack(omitted_by_budget=3).content_hash
    )


def test_the_pack_remembers_the_similarity_the_model_it_came_from_and_what_degraded() -> None:
    pack = make_pack(
        best_similarity=0.81,
        embedding_model="gemini-embedding-2",
        omitted_by_budget=2,
        retrieval_degraded=("vector_not_indexed",),
    )

    assert pack.best_similarity == 0.81
    assert pack.embedding_model == "gemini-embedding-2"
    assert pack.omitted_by_budget == 2
    assert pack.retrieval_degraded == ("vector_not_indexed",)


@pytest.mark.spec("005-FR-008")
def test_only_a_verified_current_edition_may_be_presented_as_current() -> None:
    allowed = {status for status in Verification if status.may_be_presented_as_current}

    assert allowed == {Verification.VERIFIED_CURRENT}


def test_an_unknown_status_from_another_context_is_read_as_unknown_never_as_verified() -> None:
    assert Verification.parse("verified_current") is Verification.VERIFIED_CURRENT
    assert Verification.parse("unverified") is Verification.UNVERIFIED
    assert Verification.parse("official") is Verification.UNKNOWN
    assert Verification.parse("") is Verification.UNKNOWN
