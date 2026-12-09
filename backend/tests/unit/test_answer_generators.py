"""Which generator each configuration builds, and the evaluation-only cache."""

from pathlib import Path

import pytest

from drtc_chatbot.bootstrap.container import build_answer_generator, describe_generator
from drtc_chatbot.contexts.consultation.application.dto import GenerationRequest
from drtc_chatbot.contexts.consultation.domain.answer import DraftAnswer, Outcome
from drtc_chatbot.contexts.consultation.infrastructure.chat_completions_generator import (
    ChatCompletionsAnswerGenerator,
)
from drtc_chatbot.contexts.consultation.infrastructure.eval_cache import (
    CachingAnswerGenerator,
    draft_from_json,
    draft_to_json,
)
from drtc_chatbot.contexts.consultation.infrastructure.fake_generators import (
    ExtractiveAnswerGenerator,
)
from tests.conftest import make_settings
from tests.unit.consultation.factories import make_pack
from tests.unit.consultation.fakes import SpyGenerator
from tests.unit.consultation.test_ask_question import honest_draft

OPENAI = "sk-test-NOT-A-REAL-KEY-0123456789"  # a fake key
GEMINI = "gemini-test-NOT-A-REAL-KEY-0123456789"  # a fake key


@pytest.mark.spec("005-FR-032")
def test_none_builds_nothing_fake_builds_the_demo_and_each_real_provider_its_adapter() -> None:
    assert build_answer_generator(make_settings()) is None
    assert isinstance(
        build_answer_generator(make_settings(answer_provider="fake")), ExtractiveAnswerGenerator
    )

    gemini = build_answer_generator(make_settings(answer_provider="gemini", gemini_api_key=GEMINI))
    openai = build_answer_generator(
        make_settings(
            answer_provider="openai", openai_api_key=OPENAI, openai_answer_model="gpt-6-luna"
        )
    )

    assert isinstance(gemini, ChatCompletionsAnswerGenerator) and (
        gemini.provider,
        gemini.model,
    ) == ("gemini", "gemini-3.5-flash-lite")
    assert isinstance(openai, ChatCompletionsAnswerGenerator) and (
        openai.provider,
        openai.model,
    ) == ("openai", "gpt-6-luna")
    assert gemini.external and openai.external and not gemini.demo


@pytest.mark.spec("005-FR-032")
def test_the_models_come_from_the_configuration_never_from_an_alias() -> None:
    chosen = build_answer_generator(
        make_settings(
            answer_provider="gemini",
            gemini_api_key=GEMINI,
            gemini_answer_model="gemini-3.5-flash-lite",
        )
    )

    assert chosen is not None and chosen.model == "gemini-3.5-flash-lite"


@pytest.mark.spec("005-FR-042")
def test_what_a_person_sees_before_sending_is_estimated_from_the_generator_that_will_receive_the_text() -> (
    None
):
    settings = make_settings(
        answer_provider="openai", openai_api_key=OPENAI, openai_answer_model="gpt-6-luna"
    )
    cheap = describe_generator(settings, build_answer_generator(settings))
    pricey = describe_generator(
        make_settings(
            answer_provider="openai", openai_api_key=OPENAI, openai_answer_model="gpt-6.2-astra"
        ),
        build_answer_generator(
            make_settings(
                answer_provider="openai", openai_api_key=OPENAI, openai_answer_model="gpt-6.2-astra"
            )
        ),
    )
    unknown = make_settings(
        answer_provider="openai", openai_api_key=OPENAI, openai_answer_model="gpt-9-imaginary"
    )

    assert (
        cheap is not None
        and cheap.external
        and cheap.worst_case_cost_usd is not None
        and cheap.worst_case_cost_usd < 0.10
    )
    assert (
        pricey is not None
        and pricey.worst_case_cost_usd is not None
        and pricey.worst_case_cost_usd > 0.10
    )  # over the default cap
    assert "30 días" in (cheap.data_notice or "")
    assert describe_generator(unknown, build_answer_generator(unknown)).worst_case_cost_usd is None  # type: ignore[union-attr]
    assert describe_generator(make_settings(), None) is None
    demo = describe_generator(make_settings(answer_provider="fake"), ExtractiveAnswerGenerator())
    assert demo is not None and demo.external is False and demo.worst_case_cost_usd == 0.0


def test_a_draft_survives_the_trip_to_the_cache_file_and_back() -> None:
    draft = honest_draft()

    assert draft_from_json(draft_to_json(draft)) == draft
    refusal = DraftAnswer(Outcome.INSUFFICIENT_EVIDENCE, missing_information="El tipo de vehículo")
    assert draft_from_json(draft_to_json(refusal)) == refusal


@pytest.mark.spec("005-FR-042")
async def test_the_cache_pays_once_per_question_evidence_prompt_and_model(tmp_path: Path) -> None:
    inner = SpyGenerator(
        draft=honest_draft(), external=True, provider="gemini", model="gemini-3.8-flash"
    )
    cache = CachingAnswerGenerator(inner, tmp_path / "cache")
    request = GenerationRequest("¿Cuándo se cancela?", make_pack(), "answer.v1")

    first = await cache.generate(request)
    second = await cache.generate(request)
    other_question = await cache.generate(
        GenerationRequest("¿Otra cosa?", make_pack(), "answer.v1")
    )

    assert len(inner.received) == 2  # the repeated question was read back, the other one paid for
    assert (cache.hits, cache.misses) == (1, 2)
    assert second.draft == first.draft == other_question.draft
    assert (first.tokens_in, second.tokens_in, second.tokens_out) == (
        1000,
        0,
        0,
    )  # a hit costs nothing
    assert (cache.provider, cache.model, cache.external, cache.demo) == (
        "gemini",
        "gemini-3.8-flash",
        True,
        False,
    )
    names = [p.name for p in (tmp_path / "cache").iterdir()]
    assert len(names) == 2 and all(
        len(n) == 69 for n in names
    )  # a hash, never the question as a name
    assert "cancela" not in " ".join(names)
