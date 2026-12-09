"""Errors of the consultation context carry a stable code and a FIXED message: they cannot be given text."""

import pytest

from drtc_chatbot.contexts.consultation.domain.errors import (
    ConsultationBusyError,
    DailyCapReachedError,
    GenerationFailure,
    GenerationUnavailableError,
    QuestionInvalidError,
    QuestionProblem,
    RateLimitedError,
)
from drtc_chatbot.shared_kernel.domain import DomainError

CANARY = "mi DNI es 45678912 y la placa ABC-123"


@pytest.mark.spec("005-FR-028")
def test_every_error_is_a_domain_error_with_its_own_stable_code() -> None:
    errors = [
        QuestionInvalidError(QuestionProblem.EMPTY),
        GenerationUnavailableError(GenerationFailure.TIMEOUT),
        ConsultationBusyError(),
        RateLimitedError(retry_after_seconds=12),
        DailyCapReachedError(),
    ]

    assert all(isinstance(error, DomainError) for error in errors)
    assert [error.code for error in errors] == [
        "question_invalid",
        "generation_unavailable",
        "consultation_busy",
        "rate_limited",
        "daily_cap_reached",
    ]


@pytest.mark.spec("005-FR-028")
def test_the_errors_that_could_carry_a_question_refuse_free_text() -> None:
    with pytest.raises(TypeError):
        QuestionInvalidError(CANARY)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        GenerationUnavailableError(CANARY)  # type: ignore[arg-type]


@pytest.mark.spec("005-FR-001")
def test_an_invalid_question_says_the_limits_in_spanish_without_echoing_anything() -> None:
    empty = QuestionInvalidError(QuestionProblem.EMPTY)
    too_long = QuestionInvalidError(QuestionProblem.TOO_LONG)

    assert "1" in empty.message
    assert "600" in empty.message
    assert "600" in too_long.message
    assert empty.message != too_long.message


def test_every_generation_failure_has_a_distinct_fixed_message_that_never_has_a_key_or_a_question() -> (
    None
):
    messages = {
        failure: GenerationUnavailableError(failure).message for failure in GenerationFailure
    }

    assert len(set(messages.values())) == len(GenerationFailure)
    assert all("sk-" not in message and "AIza" not in message for message in messages.values())


def test_the_rate_limit_error_keeps_the_seconds_to_wait_for_the_retry_after_header() -> None:
    error = RateLimitedError(retry_after_seconds=30)

    assert error.retry_after_seconds == 30
    assert "30" in error.message
