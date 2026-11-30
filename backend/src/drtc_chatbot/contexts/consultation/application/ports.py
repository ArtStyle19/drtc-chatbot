"""What the consultation needs from the outside: evidence from the norms and an author for the answer."""

from typing import Protocol

from drtc_chatbot.contexts.consultation.application.dto import (
    Generation,
    GenerationRequest,
    RetrievedEvidence,
)
from drtc_chatbot.contexts.consultation.application.metrics import ConsultationMetrics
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


class MetricsSink(Protocol):
    """Where the numbers of a finished consultation go. Never receives text."""

    def record(self, metrics: ConsultationMetrics) -> None: ...
