"""Safety nets of a consultation: simultaneous runs, rate per session and global, a daily spend cap and a cost
cap per question.

IN MEMORY and PER PROCESS (spec 005, research R19): with several workers each has its own counters, so the real
ceiling is the sum. They stop a runaway loop or a curious click, they are not accounting. The clock is injected
so that the tests need no ``sleep``.
"""

import contextlib
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from drtc_chatbot.contexts.consultation.domain.errors import (
    ConsultationBusyError,
    DailyCapReachedError,
    RateLimitedError,
)

_WINDOW_SECONDS = 60.0
_PRUNE_ABOVE = 1024


@dataclass(frozen=True, slots=True)
class LimitSettings:
    max_concurrent: int
    session_per_minute: int
    global_per_minute: int
    max_cost_per_query_usd: float
    daily_cost_cap_usd: float


class ConsultationLimits:
    def __init__(
        self,
        settings: LimitSettings,
        *,
        monotonic: Callable[[], float],
        today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
    ) -> None:
        self._settings = settings
        self._monotonic = monotonic
        self._today = today
        self._running = 0
        self._by_session: defaultdict[str, deque[float]] = defaultdict(deque)
        self._global: deque[float] = deque()
        self._day = today()
        self._spent_today = 0.0

    # -------------------------------------------------------------------------------------- admission
    def admit(self, session_key: str) -> None:
        """Counts the consultation or raises: daily cap, then global and per-session rate."""
        self._roll_day()
        if self._spent_today >= self._settings.daily_cost_cap_usd:
            raise DailyCapReachedError
        now = self._monotonic()
        mine = self._by_session[session_key]
        self._forget_old(mine, now)
        self._forget_old(self._global, now)
        for window, allowed in (
            (mine, self._settings.session_per_minute),
            (self._global, self._settings.global_per_minute),
        ):
            if len(window) >= allowed:
                raise RateLimitedError(max(1, int(window[0] + _WINDOW_SECONDS - now) + 1))
        mine.append(now)
        self._global.append(now)
        self._prune(now)

    def ensure_capacity(self) -> None:
        """Refuses early (before a stream opens) when every slot is taken; the slot itself is taken by ``slot``."""
        if self._running >= self._settings.max_concurrent:
            raise ConsultationBusyError

    @contextlib.contextmanager
    def slot(self) -> Iterator[None]:
        """One of the simultaneous runs; refuses at once (a person should not queue behind a slow provider)."""
        if self._running >= self._settings.max_concurrent:
            raise ConsultationBusyError
        self._running += 1
        try:
            yield
        finally:
            self._running -= 1

    # ------------------------------------------------------------------------------------------ money
    def cost_allowed(self, worst_case_usd: float | None) -> bool:
        """An unknown price is not allowed: nothing is spent on a guess."""
        return (
            worst_case_usd is not None and worst_case_usd <= self._settings.max_cost_per_query_usd
        )

    def record_spend(self, usd: float | None) -> None:
        self._roll_day()
        if usd is not None:
            self._spent_today += usd

    @property
    def running(self) -> int:
        return self._running

    # ------------------------------------------------------------------------------------- internals
    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day, self._spent_today = today, 0.0

    def _prune(self, now: float) -> None:
        """Sessions that have been quiet for a minute are forgotten, so the table cannot grow without bound."""
        if len(self._by_session) <= _PRUNE_ABOVE:
            return
        for key in list(self._by_session):
            self._forget_old(self._by_session[key], now)
            if not self._by_session[key]:
                del self._by_session[key]

    @staticmethod
    def _forget_old(window: deque[float], now: float) -> None:
        while window and now - window[0] >= _WINDOW_SECONDS:
            window.popleft()
