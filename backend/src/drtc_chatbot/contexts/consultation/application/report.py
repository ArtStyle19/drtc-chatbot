"""The report of an answer evaluation: figures for the gate and a sheet a legal reviewer can read."""

from dataclasses import dataclass, field
from typing import Any

from drtc_chatbot.contexts.consultation.domain.evaluation import CaseResult, EvalCase


@dataclass(frozen=True, slots=True)
class CaseDetail:
    case: EvalCase
    result: CaseResult
    answer_lines: tuple[str, ...] = ()  # "Conclusión: <text> — «quote» (server citation)"
    passages: tuple[tuple[str, str], ...] = ()  # (server citation, passage text) the model read


@dataclass(frozen=True, slots=True)
class AnswersReport:
    generated_at: str
    dataset: str
    generator: str  # oracle | adversarial | extractive | <provider>/<model>
    retrieval: str  # lexical | hybrid
    metrics: dict[str, Any]
    metrics_approved: dict[str, Any]  # the same figures over approved questions only
    approved_questions: int
    details: tuple[CaseDetail, ...] = field(default=())
    # Set when the run gave up because the provider kept refusing: the code, and how many cases were not sent.
    stopped_because: str | None = None
    not_run: int = 0

    @property
    def draft_notice(self) -> str:
        if self.approved_questions == 0:
            return (
                "Todas las preguntas siguen en borrador: estas cifras demuestran el mecanismo, no la "
                "calidad jurídica. La certifica el revisor jurídico."
            )
        return f"{self.approved_questions} preguntas aprobadas; el resto sigue en borrador."
