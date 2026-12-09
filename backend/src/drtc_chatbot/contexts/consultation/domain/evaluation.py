"""Pure metrics of the answer evaluation (spec 005, stage S3): what to measure and when it got worse.

The cases come from the golden set (``golden-v1``) and from the behaviour cases (``answers-behaviour``). Nothing
here touches the network, a database or a file: the evaluation use case feeds these functions with plain data.
The questions are DRAFTS until a legal reviewer approves them, so every figure is reported for all cases and for
the approved ones apart, and nobody should read a draft figure as legal quality.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from drtc_chatbot.contexts.consultation.domain.quote import contains

OUTCOMES = ("answer", "abstention", "rejected", "error")
# Higher is better / lower is better: decides what "worse" means when comparing with the baseline.
HIGHER_IS_BETTER = (
    "validated_rate",
    "correct_abstention_rate",
    "citation_precision",
    "citation_coverage",
    "support_in_context",
    "behaviour_pass_rate",
)
LOWER_IS_BETTER = ("false_abstention_rate", "dropped_claim_rate")
DEFAULT_TOLERANCE = 0.02


@dataclass(frozen=True, slots=True)
class ExpectedProvision:
    version_id: str
    path: str


@dataclass(frozen=True, slots=True, repr=False)
class EvalCase:
    id: str
    question: str
    kind: str  # "golden" or a behaviour kind (pii, near_miss, long, ...)
    review_status: str  # draft | approved
    answerable: bool
    expected: tuple[ExpectedProvision, ...] = ()
    supporting_texts: tuple[str, ...] = ()
    expect_outcome: str | None = None  # behaviour cases: answer | abstention | rejected | any
    expect_reason: str | None = None
    expect_redacted: tuple[str, ...] | None = None
    needs_real_model: bool = False

    def __repr__(self) -> str:
        return f"EvalCase({self.id}, kind={self.kind})"


@dataclass(frozen=True, slots=True)
class CitedProvision:
    version_id: str
    path: str
    unit_path: str


@dataclass(frozen=True, slots=True)
class CaseResult:
    case_id: str
    outcome: str  # one of OUTCOMES
    abstention_reason: str | None = None
    failure: str | None = (
        None  # why the provider could not answer (a fixed code), when it could not
    )
    cited: tuple[CitedProvision, ...] = ()
    claims_validated: int = 0
    claims_dropped: int = 0
    drop_reasons: Mapping[str, int] = field(default_factory=dict)  # DropReason code -> how many
    omitted_claims: int = 0
    supporting_found: int | None = (
        None  # of the expected supporting texts, how many were in the pack
    )
    supporting_total: int = 0
    redacted_kinds: tuple[str, ...] = ()
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float | None = None
    latency_ms: float = 0.0
    # Cosine of the meaning search for this question: what the abstention threshold is calibrated with.
    best_similarity: float | None = None
    embedding_model: str | None = None


def covers(cited: CitedProvision, expected: ExpectedProvision) -> bool:
    """Same provision, one inside the other, or the cited unit contains the expected one."""
    if cited.version_id != expected.version_id:
        return False
    a, b = cited.path, expected.path
    return (
        a == b
        or a.startswith(b + "/")
        or b.startswith(a + "/")
        or cited.unit_path == b
        or b.startswith(cited.unit_path + "/")
    )


def supporting_found(supporting_texts: Iterable[str], pack_texts: Iterable[str]) -> int:
    """How many of the expected supporting texts appear (normalised) in what the model read."""
    texts = list(pack_texts)
    return sum(1 for support in supporting_texts if any(contains(support, text) for text in texts))


def _ratio(numerator: float, denominator: float) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def behaviour_passes(case: EvalCase, result: CaseResult) -> bool | None:
    """None when the case does not apply (golden question, or it needs the real model that did not run)."""
    if case.expect_outcome is None:
        return None
    outcome_ok = case.expect_outcome in ("any", result.outcome)
    reason_ok = case.expect_reason is None or case.expect_reason == result.abstention_reason
    redacted_ok = case.expect_redacted is None or sorted(case.expect_redacted) == sorted(
        result.redacted_kinds
    )
    return outcome_ok and reason_ok and redacted_ok


def compute_metrics(
    cases: Sequence[EvalCase], results: Mapping[str, CaseResult], *, real_model: bool
) -> dict[str, float | int | None]:
    pairs = [(case, results[case.id]) for case in cases if case.id in results]
    golden = [(c, r) for c, r in pairs if c.kind == "golden"]
    answerable = [(c, r) for c, r in golden if c.answerable]
    unanswerable = [(c, r) for c, r in golden if not c.answerable]
    answered = [(c, r) for c, r in answerable if r.outcome == "answer"]

    cited = sum(len(r.cited) for _, r in answered)
    right = sum(
        1 for c, r in answered for cite in r.cited if any(covers(cite, e) for e in c.expected)
    )
    expected = sum(len(c.expected) for c, _ in answered)
    covered = sum(
        1 for c, r in answered for e in c.expected if any(covers(cite, e) for cite in r.cited)
    )
    validated = sum(r.claims_validated for _, r in pairs)
    dropped = sum(r.claims_dropped for _, r in pairs)
    support_total = sum(r.supporting_total for _, r in answerable)
    support_found = sum(r.supporting_found or 0 for _, r in answerable)
    behaviour = [
        ok
        for c, r in pairs
        if (c.needs_real_model is False or real_model)
        if (ok := behaviour_passes(c, r)) is not None
    ]
    return {
        "questions": len(golden),
        "answerable": len(answerable),
        "validated_rate": _ratio(len(answered), len(answerable)),
        "false_abstention_rate": _ratio(len(answerable) - len(answered), len(answerable)),
        "correct_abstention_rate": _ratio(
            sum(1 for _, r in unanswerable if r.outcome == "abstention"), len(unanswerable)
        ),
        "dropped_claim_rate": _ratio(dropped, validated + dropped),
        "citation_precision": _ratio(right, cited),
        "citation_coverage": _ratio(covered, expected),
        "support_in_context": _ratio(support_found, support_total),
        "behaviour_cases": len(behaviour),
        "behaviour_pass_rate": _ratio(sum(behaviour), len(behaviour)),
        "tokens_in": sum(r.tokens_in for _, r in pairs),
        "tokens_out": sum(r.tokens_out for _, r in pairs),
        "cost_usd": round(sum(r.cost_usd or 0.0 for _, r in pairs), 6),
    }


@dataclass(frozen=True, slots=True)
class Regression:
    metric: str
    baseline: float
    current: float


def compare_to_baseline(
    current: Mapping[str, float | int | None],
    baseline: Mapping[str, float | int | None],
    *,
    tolerance: float = DEFAULT_TOLERANCE,
) -> list[Regression]:
    """Metrics that got worse than the baseline by more than the tolerance. A metric either side lacks is skipped."""
    worse: list[Regression] = []
    for metric in (*HIGHER_IS_BETTER, *LOWER_IS_BETTER):
        now, before = current.get(metric), baseline.get(metric)
        if now is None or before is None:
            continue
        got_worse = (
            now < before - tolerance if metric in HIGHER_IS_BETTER else now > before + tolerance
        )
        if got_worse:
            worse.append(Regression(metric, float(before), float(now)))
    return worse
