"""Numeric grounding: a claim cannot change a figure of the norm."""

import pytest

from drtc_chatbot.contexts.consultation.domain.numbers import (
    identifiers_in,
    number_forms,
    numbers_in,
    ungrounded,
)

EVIDENCE = (
    "El plazo para interponer recursos es de quince (15) días perentorios. La multa es de 0,5 UIT "
    "y la autorización dura 5 años. Ley N.° 27181, art. 218.2, D.S. N.° 017-2009-MTC."
)


@pytest.mark.spec("005-FR-017")
@pytest.mark.parametrize(
    ("claim", "expected"),
    [
        ("El plazo es de quince (15) días", ["15"]),
        ("La multa es de 0,5 UIT", ["0,5"]),
        ("Cobra un 30% más", ["30"]),
        ("Pagará S/ 400 de multa", ["400"]),
        ("Desde el 2019 se exige", ["2019"]),
        ("Dura 5 años y 10 meses", ["5", "10"]),
        ("El importe es 1.000 soles", ["1.000"]),
    ],
)
def test_the_figures_of_a_claim_are_found(claim: str, expected: list[str]) -> None:
    assert numbers_in(claim) == expected


@pytest.mark.spec("005-FR-017")
@pytest.mark.parametrize(
    "claim",
    [
        "Según la Ley 27181",
        "Según la Ley N.° 27181",
        "El D.S. N.° 017-2009-MTC lo regula",
        "El DS 017-2009-MTC lo regula",
        "Lo dice el artículo 218.2",
        "Lo dice el art. 5",
        "El numeral 24.1 y el literal e",
        "Véase el Anexo 2 del RENAT",
        "En la página 36 del documento",
        "La Resolución Directoral N.° 123-2020-MTC/15 lo aprueba",
        "Los arts. 5 y 6 lo regulan",
    ],
)
def test_the_numbers_of_legal_identifiers_are_not_counted_as_figures(claim: str) -> None:
    assert numbers_in(claim) == []


@pytest.mark.spec("005-FR-017")
def test_a_word_between_the_name_and_the_number_does_not_hide_a_figure() -> None:
    """ "La resolución dispone 30 días": 30 is a figure, not the number of a resolution."""
    assert numbers_in("La resolución dispone 30 días") == ["30"]
    assert numbers_in("La ley fija 15 días") == ["15"]


@pytest.mark.spec("005-FR-017")
def test_the_identifiers_a_claim_mentions_are_found_to_check_they_exist() -> None:
    assert identifiers_in("Según el artículo 99 y la Ley 27181") == ["99", "27181"]
    assert identifiers_in("El plazo es de 30 días") == []
    assert identifiers_in("Los arts. 5 y 6") == ["5", "6"]


@pytest.mark.spec("005-FR-017")
def test_a_changed_figure_is_not_grounded_and_an_exact_one_is() -> None:
    assert ungrounded("El plazo es de 30 días", [EVIDENCE]) == ["30"]
    assert ungrounded("El plazo es de quince (15) días", [EVIDENCE]) == []
    assert ungrounded("La multa es de 0,5 UIT", [EVIDENCE]) == []
    assert (
        ungrounded("La multa es de 5 UIT", [EVIDENCE]) == []
    )  # a "5" exists elsewhere in the text: see the next test


def test_a_figure_must_match_as_a_whole_number_not_as_part_of_another() -> None:
    evidence = "El plazo es de 15 días y la multa de 150 soles"

    assert ungrounded("Son 5 días", [evidence]) == ["5"]
    assert ungrounded("Son 1 días", [evidence]) == ["1"]
    assert ungrounded("Son 15 días", [evidence]) == []
    assert ungrounded("Son 150 soles", [evidence]) == []


@pytest.mark.spec("005-FR-017")
def test_decimals_with_a_comma_or_a_point_are_the_same_number() -> None:
    assert ungrounded("Es de 0.5 UIT", ["Es de 0,5 UIT"]) == []
    assert ungrounded("Es de 0,5 UIT", ["Es de 0.5 UIT"]) == []
    assert ungrounded("Es de 1.5 UIT", ["Es de 15 UIT"]) == ["1.5"]


def test_thousands_separators_are_recognised_but_do_not_make_other_numbers_match() -> None:
    assert number_forms("1.000") >= {"1000"}
    assert number_forms("1,000") >= {"1000"}
    assert number_forms("1.5") == {"1.5"}
    assert number_forms("1,5") == {"1.5"}
    assert ungrounded("Son 1000 soles", ["Son 1.000 soles"]) == []
    assert ungrounded("Son 1.5 soles", ["Son 1.500 soles"]) == ["1.5"]


@pytest.mark.spec("005-FR-017")
def test_an_identifier_the_claim_invents_is_not_grounded_but_a_real_one_is() -> None:
    assert ungrounded("Según el artículo 99", [EVIDENCE]) == ["99"]
    assert ungrounded("Según la Ley 27181", [EVIDENCE]) == []
    assert ungrounded("Según el art. 218.2", [EVIDENCE]) == []
    assert ungrounded("Según el D.S. N.° 017-2009-MTC", [EVIDENCE]) == []


def test_the_grounding_can_come_from_several_texts() -> None:
    assert ungrounded("Son 15 días y 30 soles", ["son 15 días", "y 30 soles"]) == []
    assert ungrounded("Son 15 días y 31 soles", ["son 15 días", "y 30 soles"]) == ["31"]


def test_a_claim_without_figures_has_nothing_to_ground() -> None:
    assert ungrounded("La habilitación se cancela por incumplimiento", []) == []
