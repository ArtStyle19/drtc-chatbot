"""What the consultation needs from the outside: evidence from the norms and an author for the answer."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from drtc_chatbot.contexts.consultation.application.dto import (
    Generation,
    GenerationRequest,
    Reformulation,
    ReformulationRequest,
    RetrievedEvidence,
)
from drtc_chatbot.contexts.consultation.application.metrics import ConsultationMetrics
from drtc_chatbot.contexts.consultation.application.report import AnswersReport
from drtc_chatbot.contexts.consultation.domain.evaluation import EvalCase
from drtc_chatbot.shared_kernel.application import Actor


class EvidenceRetriever(Protocol):
    """Anticorruption layer towards ``retrieval`` and ``legal_corpus``: units of the norms, current text only."""

    async def retrieve(
        self, actor: Actor, question: str, *, max_units: int
    ) -> RetrievedEvidence: ...


class AnswerGenerator(Protocol):
    @property
    def provider(self) -> str: ...  # "openai" | "gemini" | "fake"

    @property
    def model(self) -> str: ...  # the configured model, never an alias

    @property
    def external(self) -> bool: ...  # True when the text leaves the server

    @property
    def demo(self) -> bool: ...  # True only for the extractive demo generator

    @property
    def data_notice(self) -> str | None: ...

    async def generate(self, request: GenerationRequest) -> Generation:
        """Raises ``GenerationUnavailableError`` (fixed message, never the question, answer or key)."""
        ...


class QueryAnalyzer(Protocol):
    """Rewrites a follow-up so that it stands on its own (spec 006). It never answers."""

    @property
    def provider(self) -> str: ...

    @property
    def model(self) -> str: ...

    @property
    def external(self) -> bool: ...  # True when the conversation leaves the server

    @property
    def data_notice(self) -> str | None: ...

    async def reformulate(self, request: ReformulationRequest) -> Reformulation:
        """Raises ``GenerationUnavailableError`` (fixed message, never the conversation or the key)."""
        ...


class MetricsSink(Protocol):
    """Where the numbers of a finished consultation go. Never receives text."""

    def record(self, metrics: ConsultationMetrics) -> None: ...


class GoldenCaseSource(Protocol):
    """The reviewed questions (golden set) and the behaviour cases the answers are measured with."""

    def load(self, dataset: str) -> Sequence[EvalCase]: ...


class AnswersEvaluationStore(Protocol):
    """Where the evaluation keeps its baseline, its reports and the changelog of the baseline."""

    def read_baseline(self) -> Mapping[str, Any]: ...

    def write_baseline(
        self, metrics: Mapping[str, Any], *, reason: str, meta: Mapping[str, Any]
    ) -> None: ...

    def write_report(self, report: AnswersReport) -> tuple[Path, Path]:
        """The machine-readable report (.json) and the reviewer's sheet (.md)."""
        ...
