"""Personal identifiers are masked before anything leaves the server; legal identifiers are not touched."""

import json
from pathlib import Path

import pytest

from drtc_chatbot.contexts.consultation.domain.errors import QuestionInvalidError, QuestionProblem
from drtc_chatbot.contexts.consultation.domain.question import MAX_QUESTION_CHARS, Question
from drtc_chatbot.contexts.consultation.domain.redaction import RedactionKind, redact

GOLDEN = Path(__file__).resolve().parents[4] / "evaluation" / "datasets" / "golden-v1.jsonl"


@pytest.mark.spec("005-FR-027")
@pytest.mark.parametrize(
    ("text", "masked", "kind"),
    [
        ("Mi DNI es 45678912 y quiero saber", "Mi DNI es [DNI] y quiero saber", RedactionKind.DNI),
        ("el conductor 45678912 fue multado", "el conductor [DNI] fue multado", RedactionKind.DNI),
        ("RUC 20123456789 de la empresa", "RUC [RUC] de la empresa", RedactionKind.RUC),
        ("la empresa 10456789123 transporta", "la empresa [RUC] transporta", RedactionKind.RUC),
        ("llámeme al 951234567 por favor", "llámeme al [TELÉFONO] por favor", RedactionKind.PHONE),
        (
            "llámeme al 951 234 567 por favor",
            "llámeme al [TELÉFONO] por favor",
            RedactionKind.PHONE,
        ),
        ("celular +51 951-234-567", "celular [TELÉFONO]", RedactionKind.PHONE),
        ("fijo (051) 351234 de la oficina", "fijo [TELÉFONO] de la oficina", RedactionKind.PHONE),
        ("escriba a juan.perez@correo.com ya", "escriba a [CORREO] ya", RedactionKind.EMAIL),
        ("la placa ABC-123 chocó", "la placa [PLACA] chocó", RedactionKind.PLATE),
        ("la placa ABC123 chocó", "la placa [PLACA] chocó", RedactionKind.PLATE),
        ("la placa abc-123 chocó", "la placa [PLACA] chocó", RedactionKind.PLATE),
        ("la placa A1B-234 chocó", "la placa [PLACA] chocó", RedactionKind.PLATE),
    ],
)
def test_personal_identifiers_are_masked(text: str, masked: str, kind: RedactionKind) -> None:
    result = redact(text)

    assert result.text == masked
    assert [(r.kind, r.count) for r in result.redactions] == [(kind, 1)]


@pytest.mark.spec("005-FR-027")
def test_several_of_the_same_kind_are_counted_and_several_kinds_are_reported_separately() -> None:
    result = redact("DNI 45678912 y 12345678; placa ABC-123; correo a@b.com")

    assert result.text == "DNI [DNI] y [DNI]; placa [PLACA]; correo [CORREO]"
    assert {(r.kind, r.count) for r in result.redactions} == {
        (RedactionKind.DNI, 2),
        (RedactionKind.PLATE, 1),
        (RedactionKind.EMAIL, 1),
    }


@pytest.mark.spec("005-FR-027")
@pytest.mark.parametrize(
    "text",
    [
        "¿Qué dice la Ley 27181 sobre el transporte?",
        "El DS 017-2009-MTC y el D.S. N.° 017-2009-MTC",
        "El art. 218.2 y el numeral 24.1 del TUO",
        "El plazo es de 30 días o de quince (15) días",
        "La multa es de 0,5 UIT, es decir S/ 2 575",
        "Resolución Directoral N.° 123-2020-MTC/15",
        "El Decreto Legislativo 1272 de 2016 y la Ley 30900",
        "Según la UIT-100 y el art-123 de nada",
        "Desde el 1 de enero de 2020 hasta el 31/12/2021",
        "Anexo 2 del RENAT, página 36",
        "La Ley N.° 27444 en su versión de 2021",
    ],
)
def test_legal_identifiers_deadlines_and_amounts_are_never_touched(text: str) -> None:
    result = redact(text)

    assert result.text == text
    assert result.redactions == ()


@pytest.mark.spec("005-FR-027")
def test_a_digit_run_inside_a_longer_number_is_not_cut_into_an_identifier() -> None:
    assert redact("El expediente 1234567890123 se archivó").redactions == ()
    assert redact("El monto de 12.345.678,90 soles").redactions == ()


@pytest.mark.spec("005-FR-028")
def test_the_result_never_prints_what_it_masked_nor_the_text() -> None:
    result = redact("Mi DNI 45678912")

    assert "45678912" not in repr(result)
    assert "Mi DNI" not in repr(result)


@pytest.mark.spec("005-FR-027")
def test_the_61_golden_questions_are_unchanged_by_the_masking() -> None:
    questions = [
        json.loads(line)["question"]
        for line in GOLDEN.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    changed = [q for q in questions if redact(q).text != q]

    assert len(questions) == 61
    assert changed == []


# ---------------------------------------------------------------------------------------------- Question
@pytest.mark.spec("005-FR-001")
def test_a_question_is_cleaned_masked_and_measured_without_ever_printing_itself() -> None:
    question = Question.create("  ¿Cuándo se cancela la habilitación?\n\n Mi DNI 45678912  ")

    assert question.text == "¿Cuándo se cancela la habilitación? Mi DNI 45678912"
    assert question.redacted == "¿Cuándo se cancela la habilitación? Mi DNI [DNI]"
    assert [(r.kind, r.count) for r in question.redactions] == [(RedactionKind.DNI, 1)]
    assert "habilitación" not in repr(question)
    assert "45678912" not in repr(question)
    assert str(len(question.text)) in repr(question)


@pytest.mark.spec("005-FR-001")
@pytest.mark.parametrize("raw", ["", "   ", "\n\t \n", "\u200b\u200b", "\x00\x01"])
def test_an_empty_question_is_refused(raw: str) -> None:
    with pytest.raises(QuestionInvalidError) as raised:
        Question.create(raw)

    assert raised.value.problem is QuestionProblem.EMPTY


@pytest.mark.spec("005-FR-001")
def test_the_limit_is_600_characters_counted_after_cleaning() -> None:
    assert MAX_QUESTION_CHARS == 600
    assert Question.create("a" * 600).text == "a" * 600
    with pytest.raises(QuestionInvalidError) as raised:
        Question.create("a" * 601)
    assert raised.value.problem is QuestionProblem.TOO_LONG
    assert Question.create("a" * 300 + "\n\n\n\n" + "b" * 296).text == "a" * 300 + " " + "b" * 296


@pytest.mark.spec("005-FR-001")
def test_an_enormous_question_is_refused_without_being_processed() -> None:
    with pytest.raises(QuestionInvalidError) as raised:
        Question.create("x" * 5_000_000)

    assert raised.value.problem is QuestionProblem.TOO_LONG


@pytest.mark.spec("005-FR-001")
def test_text_pasted_with_typographic_quotes_dashes_and_control_characters_is_cleaned() -> None:
    question = Question.create(
        "¿Qué es “habilitación vehicular” — según la norma?\u200b\x00  Gracias"
    )

    assert question.text == "¿Qué es “habilitación vehicular” — según la norma? Gracias"


@pytest.mark.spec("005-FR-027")
def test_what_is_hidden_counts_toward_nothing_the_limit_is_on_what_the_person_wrote() -> None:
    assert len(Question.create("DNI " + "4" * 8).text) == 12
