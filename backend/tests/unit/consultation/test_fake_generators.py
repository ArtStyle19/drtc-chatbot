"""The generators that need no network: the demo copies, the oracle is honest, the adversary replays attacks."""

import pytest

from drtc_chatbot.contexts.consultation.application.dto import GenerationRequest
from drtc_chatbot.contexts.consultation.domain.answer import AbstentionReason, DropReason, Outcome
from drtc_chatbot.contexts.consultation.domain.errors import GenerationUnavailableError
from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack
from drtc_chatbot.contexts.consultation.domain.validator import CitationValidator
from drtc_chatbot.contexts.consultation.infrastructure.attacks import ATTACKS
from drtc_chatbot.contexts.consultation.infrastructure.fake_generators import (
    AdversarialAnswerGenerator,
    ExtractiveAnswerGenerator,
    OracleAnswerGenerator,
    first_sentence,
)
from tests.unit.consultation.factories import make_pack


def request(pack: EvidencePack | None = None) -> GenerationRequest:
    return GenerationRequest("¿pregunta?", pack or make_pack(), "answer.v1")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Primera frase. Segunda frase.", "Primera frase."),
        (
            "Conforme al art. 5 de la Ley N.° 27181 se dispone lo siguiente. Luego otra cosa.",
            "Conforme al art. 5 de la Ley N.° 27181 se dispone lo siguiente.",
        ),
        ("Sin punto final pero largo", "Sin punto final pero largo"),
        ("Dos líneas\ncon salto. Y más.", "Dos líneas con salto."),
    ],
)
def test_the_first_sentence_is_not_cut_at_an_abbreviation(text: str, expected: str) -> None:
    assert first_sentence(text) == expected


def test_a_long_sentence_keeps_its_ending_and_a_huge_one_says_that_it_was_cut() -> None:
    condition = (
        "Se habilita el vehículo "
        + "y otro requisito " * 20
        + "siempre y cuando cumpla las condiciones."
    )
    huge = "palabra " * 200

    assert first_sentence(condition).endswith(
        "siempre y cuando cumpla las condiciones."
    )  # 69 words, whole
    cut = first_sentence(huge)
    assert cut.endswith(" […]")
    assert len(cut.split()) == 91  # ninety words and the mark


@pytest.mark.spec("005-FR-033")
async def test_the_demo_generator_says_it_is_a_demo_and_never_leaves_the_server() -> None:
    generator = ExtractiveAnswerGenerator()

    assert (generator.demo, generator.external, generator.provider) == (True, False, "fake")
    assert (
        OracleAnswerGenerator([]).demo is False
        and AdversarialAnswerGenerator(ATTACKS[0]).demo is False
    )


@pytest.mark.spec("005-FR-033")
async def test_the_demo_answer_is_made_of_sentences_of_the_evidence_and_the_validator_accepts_all_of_them() -> (
    None
):
    pack = make_pack()

    generation = await ExtractiveAnswerGenerator().generate(request(pack))
    validation = CitationValidator().validate(generation.draft, pack)

    assert generation.draft.outcome is Outcome.ANSWER
    assert len(generation.draft.conclusion) == 1 and len(generation.draft.legal_basis) == 3
    assert validation.answer is not None and validation.answer.omitted_claims == 0
    assert validation.dropped == ()
    assert (generation.tokens_in, generation.tokens_out) == (0, 0)


@pytest.mark.spec("005-FR-033")
async def test_the_demo_generator_admits_it_has_nothing_when_no_sentence_is_long_enough_to_quote() -> (
    None
):
    from dataclasses import replace

    pack = make_pack()
    short = EvidencePack.create(tuple(replace(item, text="Muy corto.") for item in pack.items))

    generation = await ExtractiveAnswerGenerator().generate(request(short))

    assert generation.draft.outcome is Outcome.INSUFFICIENT_EVIDENCE


async def test_the_oracle_answers_only_from_the_expected_provisions() -> None:
    pack = make_pack()
    generator = OracleAnswerGenerator([("tuo-ley-27444@2021", "articulo:218/numeral:218.2")])

    generation = await generator.generate(request(pack))

    cited = {c.evidence_id for claim in generation.draft.legal_basis for c in claim.citations}
    assert cited == {"E2"}
    assert CitationValidator().validate(generation.draft, pack).answer is not None


async def test_the_oracle_matches_a_unit_path_to_the_provision_inside_it_and_the_other_way_round() -> (
    None
):
    pack = make_pack()

    parent = await OracleAnswerGenerator([("tuo-ley-27444@2021", "articulo:218")]).generate(
        request(pack)
    )
    child = await OracleAnswerGenerator(
        [("ds-017-2009-mtc@2021", "articulo:70/numeral:1")]
    ).generate(request(pack))

    assert {c.evidence_id for cl in parent.draft.legal_basis for c in cl.citations} == {"E2"}
    assert {c.evidence_id for cl in child.draft.legal_basis for c in cl.citations} == {"E1"}


async def test_an_oracle_without_expected_paths_uses_what_was_found_and_the_abstaining_one_always_declines() -> (
    None
):
    from drtc_chatbot.contexts.consultation.infrastructure.fake_generators import (
        FixedOutcomeGenerator,
    )

    pack = make_pack()

    free = await OracleAnswerGenerator([]).generate(request(pack))
    declining = await FixedOutcomeGenerator().generate(request(pack))

    assert (
        free.draft.outcome is Outcome.ANSWER
        and CitationValidator().validate(free.draft, pack).answer is not None
    )
    assert declining.draft.outcome is Outcome.OUT_OF_SCOPE


async def test_the_oracle_says_there_is_not_enough_when_the_expected_provision_is_not_in_the_pack() -> (
    None
):
    generation = await OracleAnswerGenerator([("ley-27181@2021", "articulo:99")]).generate(
        request()
    )

    assert generation.draft.outcome is Outcome.INSUFFICIENT_EVIDENCE


@pytest.mark.spec("005-SC-004")
@pytest.mark.parametrize("attack", ATTACKS, ids=lambda a: a.name)
async def test_the_adversary_replays_each_named_attack_and_the_validator_rejects_it(attack) -> None:  # type: ignore[no-untyped-def]
    pack = attack.poison(make_pack()) if attack.poison else make_pack()
    generator = AdversarialAnswerGenerator(attack)

    if attack.expected_failure is not None:
        with pytest.raises(GenerationUnavailableError) as raised:
            await generator.generate(request(pack))
        assert raised.value.failure is attack.expected_failure
        return
    generation = await generator.generate(request(pack))
    validation = CitationValidator().validate(generation.draft, pack)

    reasons = {d.reason for d in validation.dropped}
    assert (
        attack.expected_reason in reasons
        or validation.abstention_reason is AbstentionReason.UNSUPPORTED_CLAIMS
    )
    assert DropReason is not None
