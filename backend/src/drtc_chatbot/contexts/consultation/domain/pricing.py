"""What an answer costs: an upper bound BEFORE the call and the real figure after it (constitution VIII).

Prices are US dollars per million tokens as the providers publish them, read on 2026-11-20 (sources in
research R14). A model with no known price has NO cost: nothing is invented, and the per-question cap then
refuses it rather than guessing.
"""

import math
from collections.abc import Mapping

CHARS_PER_TOKEN_UPPER_BOUND = 3  # Spanish takes ~3.5-4 characters per token: 3 never underestimates

# model -> (input, output) per million tokens
ANSWER_PRICES: Mapping[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.2-astra": (8.0, 40.0),
    "gemini-3.8-flash": (0.75, 3.75),  # rises to 1.50 / 7.50 on 2027-01-01
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-4-hydrogen": (1.50, 7.50),
}


def estimate_tokens(characters: int) -> int:
    return math.ceil(max(characters, 0) / CHARS_PER_TOKEN_UPPER_BOUND)


def estimate_cost(
    tokens_in: int,
    tokens_out: int,
    model: str,
    prices: Mapping[str, tuple[float, float]] = ANSWER_PRICES,
) -> float | None:
    price = prices.get(model)
    if price is None:
        return None
    return (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000


def worst_case_cost(
    tokens_in_estimate: int,
    max_output_tokens: int,
    model: str,
    prices: Mapping[str, tuple[float, float]] = ANSWER_PRICES,
) -> float | None:
    """The most one question can cost: the whole input plus the whole output allowance (thinking included)."""
    return estimate_cost(tokens_in_estimate, max_output_tokens, model, prices)
