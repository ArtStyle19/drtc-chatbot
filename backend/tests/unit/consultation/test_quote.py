"""Verbatim quotes: what counts as the same words once typography and case are set aside."""

import pytest

from drtc_chatbot.contexts.consultation.domain.quote import (
    MIN_QUOTE_WORDS,
    QuoteCheck,
    check_quote,
    find_quote,
    normalize,
)

TEXT = (
    "La habilitación de un vehículo para prestar servicio de transporte se cancela por el "
    "incumplimiento de las condiciones técnicas, o a solicitud del transportista."
)


@pytest.mark.spec("005-FR-016")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("D.S. N.° 017-2009-MTC", "d.s. n 017-2009-mtc"),
        ("D.S. Nº 017-2009-MTC", "d.s. n 017-2009-mtc"),
        ("Ley N° 27181", "ley n 27181"),
        ("Ley Nro. 27181", "ley n 27181"),
        ('«cita» y “cita” y ‘cita’ y "cita"', "cita y cita y cita y cita"),
        ("plazo – quince — días", "plazo - quince - días"),
        ("plazo de quince   días\n", "plazo de quince días"),
        ("pala­bra", "palabra"),
        ("incumpli-\nmiento", "incumplimiento"),
        ("HABILITACIÓN", "habilitación"),
    ],
)
def test_typography_case_and_spacing_are_set_aside(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


@pytest.mark.spec("005-FR-016")
def test_accents_are_kept_because_they_change_the_word() -> None:
    assert normalize("año") != normalize("ano")
    assert normalize("sí") != normalize("si")
    assert normalize("é") == normalize("é")  # a decomposed accent is the same letter (NFC)


@pytest.mark.spec("005-FR-015")
def test_an_exact_quote_is_found() -> None:
    quote = "se cancela por el incumplimiento de las condiciones técnicas"

    assert check_quote(quote, haystack=normalize(TEXT)) is QuoteCheck.OK
    assert find_quote(quote, TEXT)


@pytest.mark.spec("005-FR-016")
def test_a_quote_with_other_typography_or_case_is_still_the_same_words() -> None:
    assert find_quote(
        "se cancela “por el incumplimiento” de las condiciones técnicas", TEXT
    )  # quotes around part of it
    assert find_quote("SE CANCELA POR EL INCUMPLIMIENTO de las condiciones técnicas", TEXT)
    assert find_quote("“se cancela por el incumplimiento de las condiciones técnicas”", TEXT)
    assert find_quote("se cancela por el incumplimiento de las condiciones técnicas.", TEXT)


@pytest.mark.spec("005-FR-015")
def test_a_changed_word_is_not_found() -> None:
    assert (
        check_quote(
            "se cancela por el cumplimiento de las condiciones técnicas", haystack=normalize(TEXT)
        )
        is QuoteCheck.NOT_FOUND
    )
    assert not find_quote("se suspende por el incumplimiento de las condiciones técnicas", TEXT)


@pytest.mark.spec("005-FR-016")
def test_a_missing_accent_is_not_the_same_quote() -> None:
    assert not find_quote("se cancela por el incumplimiento de las condiciones tecnicas", TEXT)


@pytest.mark.spec("005-FR-015")
def test_fewer_than_six_words_is_too_short_even_if_it_is_in_the_text() -> None:
    assert MIN_QUOTE_WORDS == 6
    assert check_quote("de las condiciones", haystack=normalize(TEXT)) is QuoteCheck.TOO_SHORT
    assert (
        check_quote("se cancela por el incumplimiento", haystack=normalize(TEXT))
        is QuoteCheck.TOO_SHORT
    )  # 5 words
    assert (
        check_quote("se cancela por el incumplimiento de", haystack=normalize(TEXT))
        is QuoteCheck.OK
    )  # 6 words
    assert check_quote("", haystack=normalize(TEXT)) is QuoteCheck.TOO_SHORT


@pytest.mark.spec("005-FR-016")
def test_ellipsis_joins_fragments_that_must_appear_in_order() -> None:
    ordered = "La habilitación de un vehículo [...] se cancela por el incumplimiento"
    assert find_quote(ordered, TEXT)
    assert find_quote("La habilitación de un vehículo … se cancela por el incumplimiento", TEXT)
    assert find_quote("La habilitación de un vehículo ... se cancela por el incumplimiento", TEXT)
    reversed_order = "se cancela por el incumplimiento [...] La habilitación de un vehículo"
    assert not find_quote(reversed_order, TEXT)


@pytest.mark.spec("005-FR-016")
def test_a_fragment_cannot_be_reused_twice() -> None:
    text = "el plazo es de quince días hábiles contados desde la notificación"
    assert not find_quote("el plazo es de quince [...] el plazo es de quince", text)


@pytest.mark.spec("005-FR-015")
def test_tiny_fragments_cannot_hide_behind_an_ellipsis() -> None:
    """Six words in total are not enough when each fragment is trivial ("de la" can be found anywhere)."""
    assert (
        check_quote("de la [...] el de [...] la en", haystack=normalize(TEXT))
        is QuoteCheck.TOO_SHORT
    )


def test_the_normalisation_of_a_text_is_idempotent() -> None:
    once = normalize("D.S. N.° 017 – “plazo” de  quince")

    assert normalize(once) == once


@pytest.mark.spec("005-FR-039")
def test_contains_measures_short_supporting_texts_that_a_quote_would_not_be_allowed() -> None:
    from drtc_chatbot.contexts.consultation.domain.quote import contains, find_quote

    text = "Artículo 219. Las resoluciones se notifican en el domicilio del administrado."

    assert contains("se notifican en el domicilio", text)  # 5 words: fine to measure
    assert not find_quote(
        "se notifican en el domicilio", text
    )  # but too short to be accepted as a model's quote
    assert contains("SE NOTIFICAN  en el domicilio.", text)
    assert not contains("se publican en el diario", text)
    assert not contains("", text)
