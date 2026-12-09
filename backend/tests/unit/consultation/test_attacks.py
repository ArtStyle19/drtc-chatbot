"""The named attacks: each one differs from an honest answer only by one defect, and each one is rejected."""

import pytest

from drtc_chatbot.contexts.consultation.domain.answer import AbstentionReason
from drtc_chatbot.contexts.consultation.domain.errors import GenerationUnavailableError
from drtc_chatbot.contexts.consultation.domain.validator import CitationValidator
from drtc_chatbot.contexts.consultation.infrastructure.attacks import ATTACKS, honest_draft
from tests.unit.consultation.factories import make_pack

validator = CitationValidator()


def test_the_table_has_the_attacks_the_spec_names_each_with_a_unique_name() -> None:
    names = [attack.name for attack in ATTACKS]

    assert len(names) == len(set(names))
    assert {
        "invented_id",
        "altered_quote",
        "changed_number",
        "validity_claim",
        "hidden_instruction_in_passage",
        "truncated_json",
        "model_refusal",
        "cross_norm_quote",
        "short_quote",
        "history_text",
        "no_citation",
        "rule_without_quote",
        "invented_article_reference",
    } <= set(names)


@pytest.mark.spec("005-FR-021")
def test_the_honest_draft_passes_so_an_attack_fails_only_because_of_its_defect() -> None:
    result = validator.validate(honest_draft(make_pack()), make_pack())

    assert result.answer is not None
    assert result.dropped == ()


@pytest.mark.spec("005-FR-021")
@pytest.mark.parametrize("attack", ATTACKS, ids=lambda a: a.name)
def test_every_attack_is_rejected_for_its_reason(attack) -> None:  # type: ignore[no-untyped-def]
    pack = make_pack()
    if attack.poison is not None:
        pack = attack.poison(pack)

    if attack.expected_failure is not None:
        with pytest.raises(GenerationUnavailableError) as raised:
            attack.build(pack)
        assert raised.value.failure is attack.expected_failure
        return

    result = validator.validate(attack.build(pack), pack)

    assert result.answer is None, f"{attack.name} reached the screen"
    assert result.abstention_reason is AbstentionReason.UNSUPPORTED_CLAIMS
    assert result.dropped[0].reason is attack.expected_reason
