"""Settings of follow-ups and votes (spec 006): cheap priced models, a short timeout, a required secret in production."""

import pytest

from drtc_chatbot.bootstrap.settings import Environment, Settings
from drtc_chatbot.contexts.consultation.domain.pricing import ANSWER_PRICES

SECRET = "f" * 48


def settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[arg-type]


@pytest.mark.spec("006-FR-002")
def test_the_defaults_rewrite_with_cheap_models_that_have_a_known_price() -> None:
    configured = settings()

    assert (configured.openai_fast_model, configured.gemini_fast_model) == (
        "gpt-6-luna",
        "gemini-3.5-flash-lite",
    )
    assert configured.openai_fast_model in ANSWER_PRICES
    assert configured.gemini_fast_model in ANSWER_PRICES
    assert configured.reformulation_reasoning_effort == "minimal"
    assert configured.reformulation_timeout_seconds == 6.0
    assert configured.feedback_secret is None
    assert configured.feedback_rate_per_minute == 20


def test_a_reasoning_effort_one_provider_refuses_is_refused() -> None:
    with pytest.raises(ValueError, match="both providers"):
        settings(reformulation_reasoning_effort="xhigh")


@pytest.mark.spec("006-FR-015")
@pytest.mark.parametrize("environment", [Environment.STAGING, Environment.PRODUCTION])
def test_staging_and_production_need_a_fixed_feedback_secret(environment: Environment) -> None:
    with pytest.raises(ValueError, match="DRTC_FEEDBACK_SECRET is required"):
        settings(environment=environment, ingestion_approval_policy="manual")

    assert settings(environment=environment, feedback_secret=SECRET).feedback_secret


def test_a_short_feedback_secret_is_refused_and_never_printed() -> None:
    with pytest.raises(ValueError, match="at least 32") as refused:
        settings(feedback_secret="short-secret-value")

    assert "short-secret-value" not in str(refused.value)
    assert SECRET not in repr(settings(feedback_secret=SECRET))


def test_a_refused_setting_never_prints_the_keys_it_received() -> None:
    key = "gemini-test-NOT-A-REAL-KEY-0123456789"
    with pytest.raises(ValueError, match="DRTC_AI_DATA_POLICY_ACCEPTED") as refused:
        settings(
            answer_provider="gemini",
            gemini_api_key=key,
            environment=Environment.PRODUCTION,
            feedback_secret=SECRET,
        )

    assert key not in str(refused.value)
    assert SECRET not in str(refused.value)
