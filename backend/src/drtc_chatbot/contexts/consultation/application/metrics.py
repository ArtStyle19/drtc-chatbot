"""What is known about a finished consultation, as numbers and codes: NEVER the question or the answer.

The metrics are the only trace a consultation leaves (constitution VI): enough to tell whether the assistant works
(abstentions, dropped claims, cost, latency) and nothing that identifies what a person asked.
"""

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True, slots=True)
class ConsultationMetrics:
    outcome: str  # answer | abstention | error
    abstention_reason: str | None = None
    failure: str | None = None  # GenerationFailure code when the provider could not answer
    provider: str | None = None
    model: str | None = None
    prompt_version: str | None = None
    prompt_hash: str | None = None
    evidence_hash: str | None = None
    evidence_items: int = 0
    omitted_by_budget: int = 0
    best_similarity: float | None = None
    embedding_model: str | None = None
    redactions: dict[str, int] = field(default_factory=dict)
    claims_validated: int = 0
    claims_dropped: dict[str, int] = field(default_factory=dict)
    omitted_claims: int = 0
    tokens_in: int | None = None
    tokens_out: int | None = None
    usage_estimated: bool | None = None
    cost_usd: float | None = None
    latency_ms: dict[str, float] = field(default_factory=dict)
    question_chars: int = 0
    degraded: tuple[str, ...] = ()
    gate1_observed: bool = False
    # Follow-ups (spec 006): how the question was understood and what the rewrite cost, apart.
    follow_up: bool = False
    history_turns: int = 0
    understanding: str | None = None  # original | reformulated | corrected | combined
    understanding_cause: str | None = None
    reformulation_failure: str | None = None  # GenerationFailure code of the analyzer
    reformulation_tokens_in: int | None = None
    reformulation_tokens_out: int | None = None
    reformulation_cost_usd: float | None = None

    def as_fields(self) -> dict[str, object]:
        return asdict(self)
