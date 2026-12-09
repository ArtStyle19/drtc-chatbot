"""The safety nets: deterministic, with an injected clock (no sleeping)."""

import pytest

from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.contexts.consultation.domain.errors import (
    ConsultationBusyError,
    DailyCapReachedError,
    RateLimitedError,
)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.day = "2026-11-30"


def limits(clock: Clock, **overrides: float) -> ConsultationLimits:
    settings = LimitSettings(
        max_concurrent=int(overrides.get("max_concurrent", 2)),
        session_per_minute=int(overrides.get("session", 3)),
        global_per_minute=int(overrides.get("global_", 5)),
        max_cost_per_query_usd=overrides.get("per_query", 0.10),
        daily_cost_cap_usd=overrides.get("daily", 1.0),
    )
    return ConsultationLimits(settings, monotonic=lambda: clock.now, today=lambda: clock.day)


@pytest.mark.spec("005-FR-030")
def test_the_session_limit_refuses_the_next_one_and_says_when_to_come_back() -> None:
    clock = Clock()
    guard = limits(clock)
    for _ in range(3):
        guard.admit("anonymous:a")

    with pytest.raises(RateLimitedError) as raised:
        guard.admit("anonymous:a")

    assert 1 <= raised.value.retry_after_seconds <= 61
    guard.admit("anonymous:b")  # another person is not affected


@pytest.mark.spec("005-FR-030")
def test_the_window_slides_a_minute_later_the_person_can_ask_again() -> None:
    clock = Clock()
    guard = limits(clock)
    for _ in range(3):
        guard.admit("a")
    clock.now += 59
    with pytest.raises(RateLimitedError):
        guard.admit("a")

    clock.now += 2

    guard.admit("a")


@pytest.mark.spec("005-FR-030")
def test_the_global_limit_applies_to_everybody_together() -> None:
    clock = Clock()
    guard = limits(clock)
    for person in "abcde":
        guard.admit(person)

    with pytest.raises(RateLimitedError):
        guard.admit("f")


@pytest.mark.spec("005-FR-030")
def test_simultaneous_consultations_are_capped_and_the_slot_is_always_returned() -> None:
    guard = limits(Clock())
    with guard.slot(), guard.slot():
        assert guard.running == 2
        with pytest.raises(ConsultationBusyError), guard.slot():
            pass
    assert guard.running == 0

    with pytest.raises(RuntimeError), guard.slot():
        raise RuntimeError("the consultation failed")
    assert guard.running == 0


@pytest.mark.spec("005-FR-030")
def test_the_daily_cap_stops_new_consultations_and_a_new_day_resets_it() -> None:
    clock = Clock()
    guard = limits(clock, daily=1.0)
    guard.admit("a")
    guard.record_spend(0.6)
    guard.admit("b")
    guard.record_spend(0.5)

    with pytest.raises(DailyCapReachedError):
        guard.admit("c")

    clock.day = "2026-12-01"
    guard.admit("c")


@pytest.mark.spec("005-FR-030")
def test_the_cost_of_one_question_is_capped_and_an_unknown_price_is_never_allowed() -> None:
    guard = limits(Clock(), per_query=0.10)

    assert guard.cost_allowed(0.003)
    assert guard.cost_allowed(0.10)
    assert not guard.cost_allowed(0.22)
    assert not guard.cost_allowed(None)


def test_a_spend_without_a_known_cost_adds_nothing() -> None:
    clock = Clock()
    guard = limits(clock, daily=0.5)
    guard.admit("a")
    guard.record_spend(None)

    guard.admit("b")


def test_quiet_sessions_are_forgotten_so_the_table_does_not_grow_forever() -> None:
    clock = Clock()
    guard = limits(clock, session=1000, global_=100_000)
    for number in range(1100):
        guard.admit(f"s{number}")
    clock.now += 120

    guard.admit("fresh")

    assert len(guard._by_session) < 10
