"""The pack the model reads: whole provisions inside a budget, matches first, nothing unreliable."""

import pytest

from drtc_chatbot.contexts.consultation.application.dto import (
    RetrievedEvidence,
    RetrievedNode,
    RetrievedUnit,
)
from drtc_chatbot.contexts.consultation.application.evidence_pack import EvidencePackBuilder
from drtc_chatbot.contexts.consultation.domain.evidence import Verification


def node(
    path: str,
    text: str,
    *,
    unit: str = "articulo:1",
    matched: bool = False,
    warnings: tuple[str, ...] = (),
) -> RetrievedNode:
    return RetrievedNode(
        instrument_id="renat",
        instrument_short_name="RENAT",
        version_id="renat@2017",
        edition_label="2017",
        verification_status=Verification.UNVERIFIED,
        path=path,
        unit_path=unit,
        kind="articulo",
        label=path,
        text=text,
        page_start=1,
        page_end=1,
        citation=f"RENAT, {path}",
        citation_formal=f"RENAT, {path}. Edición de prueba (edición no verificada).",
        review_warnings=warnings,
        matched=matched,
    )


def evidence(*units: tuple[RetrievedNode, ...], **kwargs: object) -> RetrievedEvidence:
    return RetrievedEvidence(
        units=tuple(RetrievedUnit(n[0].unit_path, n) for n in units),
        best_similarity=kwargs.get("best_similarity", 0.8),  # type: ignore[arg-type]
        embedding_model=kwargs.get("embedding_model", "m"),  # type: ignore[arg-type]
        degraded=kwargs.get("degraded", ()),  # type: ignore[arg-type]
    )


@pytest.mark.spec("005-FR-012")
def test_ids_are_assigned_by_the_server_in_order_and_the_pack_has_a_fingerprint() -> None:
    pack = EvidencePackBuilder(max_chars=1000).build(
        evidence((node("articulo:1", "uno"), node("articulo:1/numeral:1", "dos", matched=True)))
    )

    assert [item.id for item in pack.items] == ["E1", "E2"]
    assert len(pack.content_hash) == 64
    assert (pack.best_similarity, pack.embedding_model) == (0.8, "m")


@pytest.mark.spec("005-FR-012")
def test_what_matched_comes_before_the_heading_and_the_heading_before_the_rest_of_the_unit() -> (
    None
):
    unit = (
        node("articulo:1", "encabezado"),
        node("articulo:1/numeral:1", "primero"),
        node("articulo:1/numeral:2", "segundo", matched=True),
    )

    pack = EvidencePackBuilder(max_chars=1000).build(evidence(unit))

    assert [i.path for i in pack.items] == [
        "articulo:1/numeral:2",
        "articulo:1",
        "articulo:1/numeral:1",
    ]


@pytest.mark.spec("005-FR-012")
def test_units_keep_their_relevance_order() -> None:
    pack = EvidencePackBuilder(max_chars=1000).build(
        evidence(
            (node("articulo:9", "nueve", unit="articulo:9"),),
            (node("articulo:2", "dos", unit="articulo:2"),),
        )
    )

    assert [i.path for i in pack.items] == ["articulo:9", "articulo:2"]


@pytest.mark.spec("005-FR-012")
def test_a_provision_enters_whole_or_not_at_all_and_the_ones_left_out_are_counted() -> None:
    unit = (
        node("articulo:1", "a" * 60),
        node("articulo:1/numeral:1", "b" * 60),
        node("articulo:1/numeral:2", "c" * 30),
    )

    pack = EvidencePackBuilder(max_chars=100).build(evidence(unit))

    assert [len(i.text) for i in pack.items] == [
        60,
        30,
    ]  # the 60-char numeral did not fit and was NOT cut
    assert pack.omitted_by_budget == 1
    assert sum(len(i.text) for i in pack.items) <= 100


@pytest.mark.spec("005-FR-012")
def test_an_annex_bigger_than_the_budget_enters_only_through_the_passages_that_matched() -> None:
    annex = (
        node("anexo:2", "x" * 35_000, unit="anexo:2"),
        node("anexo:2/fila:3", "fila que coincidió", unit="anexo:2", matched=True),
        node("anexo:2/fila:4", "otra fila", unit="anexo:2"),
    )

    pack = EvidencePackBuilder(max_chars=24_000).build(evidence(annex))

    assert [i.path for i in pack.items] == ["anexo:2/fila:3", "anexo:2/fila:4"]
    assert pack.omitted_by_budget == 1


@pytest.mark.spec("005-FR-012")
def test_matches_of_a_later_unit_win_the_budget_over_the_context_of_an_earlier_one() -> None:
    first = (
        node("articulo:1", "a" * 80, unit="articulo:1"),
        node("articulo:1/numeral:1", "b" * 80, unit="articulo:1", matched=True),
    )
    second = (node("articulo:2", "c" * 80, unit="articulo:2", matched=True),)

    pack = EvidencePackBuilder(max_chars=170).build(evidence(first, second))

    assert [i.path for i in pack.items] == ["articulo:1/numeral:1", "articulo:2"]


@pytest.mark.spec("005-FR-011")
def test_a_provision_whose_replacement_was_not_applied_never_enters() -> None:
    unit = (
        node("articulo:1", "texto bueno"),
        node("articulo:1/numeral:1", "texto dudoso", warnings=("paragraph_replacement_unapplied",)),
    )

    pack = EvidencePackBuilder(max_chars=1000).build(evidence(unit))

    assert [i.path for i in pack.items] == ["articulo:1"]
    assert pack.omitted_by_budget == 0  # excluded for reliability, not for the budget


@pytest.mark.spec("005-FR-011")
def test_other_warnings_travel_with_the_provision_and_blank_provisions_are_skipped() -> None:
    unit = (
        node("articulo:1", "   "),
        node("articulo:1/numeral:1", "texto", warnings=("continuation_after_quote",)),
    )

    pack = EvidencePackBuilder(max_chars=1000).build(evidence(unit))

    assert [(i.path, i.review_warnings) for i in pack.items] == [
        ("articulo:1/numeral:1", ("continuation_after_quote",))
    ]


def test_without_evidence_the_pack_is_empty_and_keeps_the_degradation_codes() -> None:
    pack = EvidencePackBuilder(max_chars=1000).build(
        RetrievedEvidence(
            units=(), best_similarity=None, embedding_model=None, degraded=("vector_unavailable",)
        )
    )

    assert len(pack) == 0
    assert pack.retrieval_degraded == ("vector_unavailable",)
