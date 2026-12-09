"""The cost of an answer: an upper bound before the call, never an invented figure."""

import pytest

from drtc_chatbot.contexts.consultation.domain.pricing import (
    ANSWER_PRICES,
    estimate_cost,
    estimate_tokens,
    worst_case_cost,
)

CAP = 0.10


@pytest.mark.spec("005-FR-030")
def test_the_prices_read_from_the_providers_pages_on_2026_11_20() -> None:
    assert ANSWER_PRICES["gpt-6-luna"] == (0.10, 0.50)
    assert ANSWER_PRICES["gpt-6.2-astra"] == (8.0, 40.0)
    assert ANSWER_PRICES["gemini-3.8-flash"] == (0.75, 3.75)
    assert ANSWER_PRICES["gemini-3.5-flash-lite"] == (0.30, 2.50)


def test_tokens_are_estimated_as_an_upper_bound_of_three_characters_per_token() -> None:
    assert estimate_tokens(0) == 0
    assert estimate_tokens(3) == 1
    assert estimate_tokens(4) == 2
    assert estimate_tokens(24_000) == 8_000


@pytest.mark.spec("005-FR-030")
def test_the_real_cost_uses_what_the_provider_reported() -> None:
    assert estimate_cost(1_000_000, 1_000_000, "gpt-6-luna") == pytest.approx(0.60)
    assert estimate_cost(8_000, 1_000, "gemini-3.8-flash") == pytest.approx(0.00975)


@pytest.mark.spec("005-FR-030")
def test_a_model_without_a_known_price_has_no_cost_never_a_made_up_one() -> None:
    assert estimate_cost(1000, 1000, "gpt-9-imaginary") is None
    assert worst_case_cost(8_000, 16_000, "gpt-9-imaginary") is None


@pytest.mark.spec("005-FR-030")
@pytest.mark.parametrize(
    ("model", "within_cap"),
    [
        ("gpt-6-luna", True),
        ("gemini-3.5-flash-lite", True),
        ("gemini-3.8-flash", True),
        ("gpt-6.2-astra", False),
        ("gemini-4-hydrogen", False),
    ],
)
def test_the_default_cost_cap_lets_the_cheap_models_through_and_stops_the_expensive_ones(
    model: str, within_cap: bool
) -> None:
    cost = worst_case_cost(8_000, 16_000, model)

    assert cost is not None
    assert (cost <= CAP) is within_cap


def test_the_worst_case_counts_the_whole_output_allowance() -> None:
    assert worst_case_cost(0, 16_000, "gpt-6-luna") == pytest.approx(16_000 * 0.50 / 1_000_000)
