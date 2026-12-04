"""Use cases of the votes (spec 006): record a vote on a result, and the report of what people think.

A vote brings back the receipt the server signed with the result; the receipt says what was voted on (outcome,
provider, model…), so the server keeps nothing between the answer and the vote, and nothing of what was asked.
"""

from collections import Counter, defaultdict, deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from drtc_chatbot.contexts.consultation.application.ports import FeedbackStore
from drtc_chatbot.contexts.consultation.domain.errors import FeedbackRateLimitedError
from drtc_chatbot.contexts.consultation.domain.feedback import (
    FeedbackReason,
    FeedbackReceipts,
    Rating,
    Vote,
)
from drtc_chatbot.shared_kernel.application import Actor

_WINDOW_SECONDS = 60.0
_PRUNE_ABOVE = 1024


class FeedbackRate:
    """Votes per minute and per session, in memory and per process (like the consultation limits)."""

    def __init__(self, per_minute: int, *, monotonic: Callable[[], float]) -> None:
        self._per_minute = per_minute
        self._monotonic = monotonic
        self._windows: defaultdict[str, deque[float]] = defaultdict(deque)

    def admit(self, session_key: str) -> None:
        now = self._monotonic()
        window = self._windows[session_key]
        while window and now - window[0] >= _WINDOW_SECONDS:
            window.popleft()
        if len(window) >= self._per_minute:
            raise FeedbackRateLimitedError(max(1, int(window[0] + _WINDOW_SECONDS - now) + 1))
        window.append(now)
        if len(self._windows) > _PRUNE_ABOVE:
            for key in [
                k for k, w in self._windows.items() if not w or now - w[-1] >= _WINDOW_SECONDS
            ]:
                del self._windows[key]


class RecordFeedback:
    def __init__(
        self,
        store: FeedbackStore,
        receipts: FeedbackReceipts,
        rate: FeedbackRate,
        *,
        now: Callable[[], datetime],
    ) -> None:
        self._store = store
        self._receipts = receipts
        self._rate = rate
        self._now = now

    async def execute(
        self, actor: Actor, receipt: str, rating: Rating, reason: FeedbackReason | None
    ) -> Vote:
        """Checks the receipt and the reason BEFORE counting the vote against the rate."""
        now = self._now()
        data = self._receipts.verify(receipt, now)
        vote = Vote.create(data, rating, reason, now)
        self._rate.admit(actor.actor_id)
        await self._store.upsert(vote)
        return vote


@dataclass(frozen=True, slots=True)
class FeedbackGroup:
    votes: int
    up: int
    reasons: Mapping[str, int]

    @property
    def satisfaction(self) -> float | None:
        return round(self.up / self.votes, 4) if self.votes else None


@dataclass(frozen=True, slots=True)
class FeedbackSummary:
    total: FeedbackGroup
    by_outcome: Mapping[str, FeedbackGroup] = field(default_factory=dict)
    by_model: Mapping[str, FeedbackGroup] = field(default_factory=dict)
    by_follow_up: Mapping[str, FeedbackGroup] = field(default_factory=dict)


def _group(votes: Sequence[Vote]) -> FeedbackGroup:
    reasons = Counter(v.reason.value for v in votes if v.reason is not None)
    return FeedbackGroup(
        votes=len(votes),
        up=sum(v.rating is Rating.UP for v in votes),
        reasons=dict(sorted(reasons.items())),
    )


def _by(votes: Sequence[Vote], key: Callable[[Vote], str]) -> dict[str, FeedbackGroup]:
    groups: defaultdict[str, list[Vote]] = defaultdict(list)
    for vote in votes:
        groups[key(vote)].append(vote)
    return {name: _group(members) for name, members in sorted(groups.items())}


class FeedbackReport:
    def __init__(self, store: FeedbackStore) -> None:
        self._store = store

    async def execute(self, *, since: datetime | None = None) -> FeedbackSummary:
        votes = list(await self._store.votes(since=since))
        return FeedbackSummary(
            total=_group(votes),
            by_outcome=_by(
                votes,
                lambda v: (
                    f"{v.receipt.outcome.value}:{v.receipt.abstention_reason}"
                    if v.receipt.abstention_reason
                    else v.receipt.outcome.value
                ),
            ),
            by_model=_by(votes, lambda v: f"{v.receipt.provider}/{v.receipt.model}"),
            by_follow_up=_by(
                votes,
                lambda v: (
                    f"seguimiento ({v.receipt.understanding.value})"
                    if v.receipt.follow_up
                    else "primera pregunta"
                ),
            ),
        )
