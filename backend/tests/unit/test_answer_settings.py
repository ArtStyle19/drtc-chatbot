"""Settings of the answers: an explicit provider, pinned models, safe in production, secrets never printed."""

import pytest

from drtc_chatbot.bootstrap.settings import Environment, Settings

OPENAI = "sk-test-NOT-A-REAL-KEY-0123456789"
GEMINI = "gemini-test-NOT-A-REAL-KEY-0123456789"


def settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


@pytest.mark.spec("005-FR-032")
def test_the_defaults_answer_with_sources_only_and_pin_cheap_models() -> None:
    configured = settings()

    assert configured.answer_provider == "none"
    assert (configured.openai_answer_model, configured.gemini_answer_model) == (
        "gpt-6-luna",
        "gemini-3.5-flash-lite",
    )
    assert configured.answer_reasoning_effort == "low"
    assert configured.answer_max_output_tokens == 16_000
    assert configured.answer_evidence_max_chars == 24_000
    assert (
        configured.answer_max_concurrent,
        configured.answer_session_rate_per_minute,
        configured.answer_global_rate_per_minute,
    ) == (4, 6, 30)
    assert (configured.answer_max_cost_per_query_usd, configured.answer_daily_cost_cap_usd) == (
        0.10,
        5.0,
    )
    assert configured.abstention_enforce is False
    assert configured.abstention_min_similarity_by_model == {
        "gemini-embedding-2": 0.68
    }  # calibrated, observing
    assert configured.ai_data_policy_accepted is False


@pytest.mark.spec("005-FR-032")
def test_a_key_alone_does_not_turn_the_answers_on_the_provider_is_an_explicit_choice() -> None:
    assert settings(gemini_api_key=GEMINI).answer_provider == "none"
    assert settings(openai_api_key=OPENAI, gemini_api_key=GEMINI).answer_provider == "none"
    assert settings(answer_provider="gemini", gemini_api_key=GEMINI).answer_provider == "gemini"
    assert settings(answer_provider="openai", openai_api_key=OPENAI).answer_provider == "openai"


@pytest.mark.spec("005-FR-032")
def test_asking_for_a_provider_without_its_key_is_a_configuration_error() -> None:
    with pytest.raises(ValueError, match="DRTC_ANSWER_PROVIDER=openai needs DRTC_OPENAI_API_KEY"):
        settings(answer_provider="openai")
    with pytest.raises(ValueError, match="DRTC_ANSWER_PROVIDER=gemini needs DRTC_GEMINI_API_KEY"):
        settings(
            answer_provider="gemini", openai_api_key=OPENAI
        )  # the other provider's key does not count


@pytest.mark.spec("005-FR-033")
@pytest.mark.parametrize("environment", [Environment.STAGING, Environment.PRODUCTION])
def test_the_demo_generator_is_refused_where_real_people_use_the_tool(
    environment: Environment,
) -> None:
    with pytest.raises(ValueError, match="not allowed in staging or production"):
        settings(answer_provider="fake", environment=environment)
    assert settings(answer_provider="fake", environment=Environment.LOCAL).answer_provider == "fake"
    assert settings(answer_provider="fake", environment=Environment.TEST).answer_provider == "fake"


@pytest.mark.spec("005-FR-034")
def test_in_production_an_external_provider_needs_the_data_policy_acknowledged() -> None:
    external = {
        "answer_provider": "gemini",
        "gemini_api_key": GEMINI,
        "environment": Environment.PRODUCTION,
        "feedback_secret": "f" * 48,
    }

    with pytest.raises(ValueError, match="DRTC_AI_DATA_POLICY_ACCEPTED=true is required"):
        settings(**external)
    assert settings(**external, ai_data_policy_accepted=True).answer_provider == "gemini"
    assert (
        settings(
            answer_provider="gemini",
            gemini_api_key=GEMINI,
            environment=Environment.STAGING,
            feedback_secret="f" * 48,
        ).answer_provider
        == "gemini"
    )
    assert (
        settings(environment=Environment.PRODUCTION, feedback_secret="f" * 48).answer_provider
        == "none"
    )  # sending nothing needs no acknowledgement


@pytest.mark.spec("005-FR-033")
def test_the_reasoning_effort_must_be_one_the_provider_accepts() -> None:
    assert settings(
        answer_provider="openai", openai_api_key=OPENAI, answer_reasoning_effort="xhigh"
    )
    with pytest.raises(ValueError, match="not valid for gemini"):
        settings(answer_provider="gemini", gemini_api_key=GEMINI, answer_reasoning_effort="xhigh")
    with pytest.raises(ValueError, match="not valid for openai"):
        settings(
            answer_provider="openai", openai_api_key=OPENAI, answer_reasoning_effort="enormous"
        )
    assert (
        settings(answer_reasoning_effort="whatever").answer_provider == "none"
    )  # not used: not validated


def test_the_limits_have_floors_so_that_a_typo_cannot_switch_the_safety_nets_off() -> None:
    for name, value in [
        ("answer_max_concurrent", 0),
        ("answer_session_rate_per_minute", 0),
        ("answer_max_cost_per_query_usd", 0),
        ("answer_timeout_seconds", 0),
        ("answer_max_output_tokens", 10),
    ]:
        with pytest.raises(ValueError, match="should be greater than"):
            settings(**{name: value})


def test_the_similarity_thresholds_come_per_embedding_model() -> None:
    configured = settings(abstention_min_similarity_by_model={"gemini-embedding-2": 0.7})

    assert configured.abstention_min_similarity_by_model == {"gemini-embedding-2": 0.7}


@pytest.mark.spec("005-FR-028")
def test_the_keys_never_show_in_repr_str_or_a_dump_with_the_answers_configured() -> None:
    configured = settings(answer_provider="gemini", gemini_api_key=GEMINI, openai_api_key=OPENAI)

    for key in (GEMINI, OPENAI):
        assert key not in repr(configured)
        assert key not in str(configured)
        assert key not in configured.model_dump_json()


def test_an_empty_variable_means_not_set_so_that_compose_can_pass_an_optional_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DRTC_EMBEDDING_PROVIDER", "")
    monkeypatch.setenv("DRTC_OPENAI_API_KEY", "")
    monkeypatch.setenv("DRTC_ANSWER_PROVIDER", "")

    configured = settings()

    assert (
        configured.embedding_provider == "none"
    )  # not an invalid literal, not "openai with an empty key"
    assert configured.openai_api_key is None
    assert configured.answer_provider == "none"
