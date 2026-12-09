"""A canary string in the question must not appear ANYWHERE the application writes: logs, metrics, errors, reprs.

The canary is unmistakable (``QZXCANARY``) and a fake DNI travels with it. Every branch is exercised: answer,
each abstention and the unexpected error.
"""

import json

import pytest
import structlog

from drtc_chatbot.contexts.consultation.application.dto import RetrievedEvidence
from drtc_chatbot.contexts.consultation.domain.answer import DraftAnswer, Outcome
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.infrastructure.structlog_metrics import StructlogMetricsSink
from tests.unit.consultation.fakes import (
    MemorySink,
    SpyGenerator,
    SpyRetriever,
    build,
    collect,
    default_evidence,
)
from tests.unit.consultation.test_ask_question import honest_draft

CANARY = "QZXCANARY"
DNI = "45678912"
QUESTION = f"{CANARY} ¿Cuándo se cancela la habilitación? Mi DNI es {DNI}"


class _Sink:
    def __init__(self) -> None:
        self.inner = MemorySink()
        self.logged = StructlogMetricsSink()

    def record(self, metrics) -> None:  # type: ignore[no-untyped-def]
        self.inner.record(metrics)
        self.logged.record(metrics)


BRANCHES = {
    "answer": lambda: (SpyRetriever(), SpyGenerator(draft=honest_draft())),
    "out_of_scope": lambda: (SpyRetriever(), SpyGenerator(draft=DraftAnswer(Outcome.OUT_OF_SCOPE))),
    "insufficient_evidence": lambda: (
        SpyRetriever(RetrievedEvidence((), None, None)),
        SpyGenerator(draft=honest_draft()),
    ),
    "search_degraded": lambda: (
        SpyRetriever(default_evidence(degraded=("vector_unavailable",))),
        SpyGenerator(draft=honest_draft()),
    ),
    "provider_failed": lambda: (
        SpyRetriever(),
        SpyGenerator(error=GenerationUnavailableError(GenerationFailure.TIMEOUT)),
    ),
    "unexpected_error": lambda: (
        SpyRetriever(error=RuntimeError(f"{CANARY} {DNI} leaked by a dependency")),
        SpyGenerator(draft=honest_draft()),
    ),
}


@pytest.mark.spec("005-FR-028")
@pytest.mark.parametrize("branch", BRANCHES)
async def test_the_question_is_in_no_log_no_metric_no_event_no_repr(branch: str) -> None:
    structlog.reset_defaults()  # other tests (create_app) configure a level that would hide the lines
    retriever, generator = BRANCHES[branch]()
    sink = _Sink()

    with structlog.testing.capture_logs() as logs:
        events = await collect(build(retriever, generator, sink=sink), QUESTION)  # type: ignore[arg-type]

    everything = [
        repr(events),
        repr(sink.inner.records),
        json.dumps(logs, default=repr),
        repr(generator.received),
    ]
    for place in everything:
        assert CANARY not in place
        assert DNI not in place
    assert any(entry["event"] in {"consultation", "consultation_failed"} for entry in logs)


# Adding a field to the metrics is a privacy decision: it must be added here on purpose, with a reviewer's eyes.
ALLOWED_FIELDS = {
    "outcome",
    "abstention_reason",
    "failure",
    "provider",
    "model",
    "prompt_version",
    "prompt_hash",
    "evidence_hash",
    "evidence_items",
    "omitted_by_budget",
    "best_similarity",
    "embedding_model",
    "redactions",
    "claims_validated",
    "claims_dropped",
    "omitted_claims",
    "tokens_in",
    "tokens_out",
    "usage_estimated",
    "cost_usd",
    "latency_ms",
    "question_chars",
    "degraded",
    "gate1_observed",
}


@pytest.mark.spec("005-FR-028")
def test_the_metrics_have_exactly_the_reviewed_fields_and_only_numbers_and_codes() -> None:
    from drtc_chatbot.contexts.consultation.application.metrics import ConsultationMetrics

    fields = ConsultationMetrics(
        outcome="answer", redactions={"dni": 1}, question_chars=40
    ).as_fields()

    assert set(fields) == ALLOWED_FIELDS
    assert all(
        isinstance(v, (str, int, float, bool, tuple, dict, type(None))) for v in fields.values()
    )
