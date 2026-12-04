"""Evaluation of follow-up questions (spec 006, research R9): does the search find what the follow-up asks?

It does NOT write answers (no cost in the big model): for each test conversation the follow-up is understood the
way the application would (``understand_follow_up``) and searched; the measure is whether the expected reading
unit comes back among the first 10. Four ways are compared: the follow-up alone (``none``), the two questions
together (``combined``), the ideal rewrite (``oracle``) and the real analyzer (``real``).
"""

import statistics
from collections import Counter
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from drtc_chatbot.contexts.consultation.application.ports import EvidenceRetriever, QueryAnalyzer
from drtc_chatbot.contexts.consultation.application.understanding import understand_follow_up
from drtc_chatbot.contexts.consultation.domain.conversation import History
from drtc_chatbot.contexts.consultation.domain.errors import GenerationFailure
from drtc_chatbot.contexts.consultation.domain.pricing import estimate_cost
from drtc_chatbot.contexts.consultation.domain.redaction import redact
from drtc_chatbot.shared_kernel.application import Actor

ANALYZERS = ("none", "combined", "oracle", "real")
TOP_K = 10
# A real run stops after this many refusals in a row (a key, a quota, a model): nothing more is sent.
_REFUSALS = frozenset(
    {
        GenerationFailure.RATE_LIMITED,
        GenerationFailure.QUOTA_EXHAUSTED,
        GenerationFailure.KEY_INVALID,
        GenerationFailure.FORBIDDEN,
        GenerationFailure.MODEL_UNKNOWN,
    }
)
# Higher is better for every metric the baseline guards.
GUARDED = ("hit_at_10", "mrr")


@dataclass(frozen=True, slots=True)
class FollowUpCase:
    id: str
    turns: tuple[tuple[str, str | None], ...]
    question: str
    standalone: str
    expected: tuple[tuple[str, str], ...]  # (version_id, path)
    review_status: str


class FollowUpCaseSource(Protocol):
    def load_follow_ups(self) -> Sequence[FollowUpCase]: ...


@dataclass(frozen=True, slots=True)
class FollowUpResult:
    id: str
    review_status: str
    mode: str
    cause: str | None
    rank: int | None  # 1-based position of the first expected unit among the first 10
    latency_ms: float
    tokens_in: int
    tokens_out: int
    cost_usd: float | None
    failure: str | None = None
    used: str = (
        ""  # the question searched (test data only: these conversations hold no personal data)
    )


@dataclass(frozen=True, slots=True)
class FollowUpReport:
    recorded_on: str
    analyzer: str  # none | combined | oracle | provider/model
    retrieval: str
    results: tuple[FollowUpResult, ...]
    metrics: Mapping[str, Any]
    stopped_because: str | None = None
    not_run: int = 0


@dataclass(frozen=True, slots=True)
class Regression:
    metric: str
    baseline: float
    current: float


def compare_follow_ups(
    current: Mapping[str, Any], baseline: Mapping[str, Any], *, tolerance: float
) -> list[Regression]:
    worse: list[Regression] = []
    for metric in GUARDED:
        before, now = baseline.get(metric), current.get(metric)
        if (
            isinstance(before, int | float)
            and isinstance(now, int | float)
            and now < before - tolerance
        ):
            worse.append(Regression(metric, float(before), float(now)))
    return worse


def _unit(path: str) -> str:
    return path.split("/", maxsplit=1)[0]


def _percentile(values: Sequence[float], share: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))]


def summarize(results: Sequence[FollowUpResult]) -> dict[str, Any]:
    total = len(results)
    ranks = [r.rank for r in results]
    causes = Counter(r.cause for r in results if r.cause)
    latencies = [r.latency_ms for r in results if r.mode != "none"]
    costs = [r.cost_usd for r in results if r.cost_usd is not None]
    return {
        "conversations": total,
        "hit_at_10": round(sum(r is not None for r in ranks) / total, 4) if total else None,
        "mrr": round(sum(1 / r for r in ranks if r) / total, 4) if total else None,
        "reformulated_rate": (
            round(sum(r.mode == "reformulated" for r in results) / total, 4) if total else None
        ),
        "combined_rate": round(sum(r.mode == "combined" for r in results) / total, 4)
        if total
        else None,
        "causes": dict(sorted(causes.items())),
        "latency_p50_ms": _percentile(latencies, 0.5),
        "latency_p95_ms": _percentile(latencies, 0.95),
        "latency_mean_ms": round(statistics.fmean(latencies), 1) if latencies else None,
        "tokens_in": sum(r.tokens_in for r in results),
        "tokens_out": sum(r.tokens_out for r in results),
        "cost_usd": round(sum(costs), 6) if costs else (0.0 if total else None),
    }


@dataclass
class EvaluateFollowUps:
    source: FollowUpCaseSource
    retriever: EvidenceRetriever
    analyzer_for: Callable[[FollowUpCase], QueryAnalyzer | None]
    analyzer: str  # one of ANALYZERS
    timeout_seconds: float
    now: Callable[[], datetime]
    give_up_after: int | None = None
    _refusals: int = field(default=0, init=False)

    async def execute(
        self,
        actor: Actor,
        *,
        label: str,
        retrieval: str,
        limit: int | None = None,
        confirm: Callable[[Sequence[FollowUpCase]], Awaitable[bool]] | None = None,
    ) -> FollowUpReport:
        cases = list(self.source.load_follow_ups())[:limit]
        if confirm is not None and not await confirm(cases):
            raise RuntimeError("Nada se envió.")
        results: list[FollowUpResult] = []
        stopped: str | None = None
        for index, case in enumerate(cases):
            result = await self._one(actor, case)
            results.append(result)
            if result.failure in {f.value for f in _REFUSALS}:
                self._refusals += 1
            else:
                self._refusals = 0
            if self.give_up_after is not None and self._refusals >= self.give_up_after:
                stopped = result.failure
                not_run = len(cases) - index - 1
                break
        else:
            not_run = 0
        return FollowUpReport(
            recorded_on=self.now().date().isoformat(),
            analyzer=label,
            retrieval=retrieval,
            results=tuple(results),
            metrics=summarize(results),
            stopped_because=stopped,
            not_run=not_run,
        )

    async def _one(self, actor: Actor, case: FollowUpCase) -> FollowUpResult:
        question = redact(case.question).text
        history = History.create(list(case.turns))
        mode, cause, latency, tokens, cost, failure = "none", None, 0.0, (0, 0), None, None
        if self.analyzer == "none":
            used = question
        else:
            analyzer = self.analyzer_for(case) if self.analyzer != "combined" else None
            done = await understand_follow_up(
                question, history, analyzer, timeout_seconds=self.timeout_seconds
            )
            understood = done.understanding
            used, mode, latency = understood.used, understood.mode.value, done.latency_ms
            cause = understood.cause.value if understood.cause else None
            failure = done.failure.value if done.failure else None
            if done.proposal is not None and analyzer is not None:
                tokens = (done.proposal.tokens_in, done.proposal.tokens_out)
                cost = estimate_cost(*tokens, analyzer.model) if analyzer.external else 0.0
        evidence = await self.retriever.retrieve(actor, used, max_units=TOP_K)
        found = [
            (node.version_id, unit.unit_path) for unit in evidence.units for node in unit.nodes[:1]
        ]
        expected = {(version, _unit(path)) for version, path in case.expected}
        rank = next((i for i, key in enumerate(found[:TOP_K], start=1) if key in expected), None)
        return FollowUpResult(
            case.id, case.review_status, mode, cause, rank, latency, *tokens, cost, failure, used
        )
