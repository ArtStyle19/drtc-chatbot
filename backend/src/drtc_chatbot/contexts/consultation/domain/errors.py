"""Errors of the consultation context.

Their messages are FIXED: none of them accepts free text, so a question, an answer or a key can never end up
in an error, a log line or a problem-details body by accident (constitution VI). The ones with a cause take an
enum, not a string.
"""

from enum import StrEnum

from drtc_chatbot.shared_kernel.domain import DomainError


class QuestionProblem(StrEnum):
    EMPTY = "empty"
    TOO_LONG = "too_long"


_QUESTION_MESSAGES = {
    QuestionProblem.EMPTY: "Escriba una pregunta de 1 a 600 caracteres.",
    QuestionProblem.TOO_LONG: "La pregunta es demasiado larga: use como máximo 600 caracteres.",
}


class QuestionInvalidError(DomainError):
    code = "question_invalid"

    def __init__(self, problem: QuestionProblem) -> None:
        if not isinstance(problem, QuestionProblem):
            raise TypeError("QuestionInvalidError takes a QuestionProblem, never free text")
        super().__init__(_QUESTION_MESSAGES[problem])
        self.problem = problem


class GenerationFailure(StrEnum):
    """Why the provider that writes answers could not give one. Never carries the provider's own words."""

    NOT_CONFIGURED = "not_configured"
    KEY_INVALID = "key_invalid"
    FORBIDDEN = "forbidden"
    MODEL_UNKNOWN = "model_unknown"
    RATE_LIMITED = "rate_limited"
    QUOTA_EXHAUSTED = "quota_exhausted"
    TIMEOUT = "timeout"
    UNREACHABLE = "unreachable"
    PROVIDER_ERROR = "provider_error"
    PROVIDER_OVERLOADED = "provider_overloaded"
    EMPTY_RESPONSE = "empty_response"
    TRUNCATED = "truncated"
    BLOCKED = "blocked"
    REFUSED = "refused"
    INVALID_SCHEMA = "invalid_schema"
    COST_CAP = "cost_cap"
    TIME_BUDGET = "time_budget"


# English on purpose: these go to the logs and the metrics, the person sees an abstention text instead.
_GENERATION_MESSAGES = {
    GenerationFailure.NOT_CONFIGURED: "No answer provider is configured",
    GenerationFailure.KEY_INVALID: "The answer provider says the API key is not valid",
    GenerationFailure.FORBIDDEN: "The answer provider says this key has no permission for this call",
    GenerationFailure.MODEL_UNKNOWN: "The answer provider does not know that model or address",
    GenerationFailure.RATE_LIMITED: "The answer provider is limiting requests (rate limit)",
    GenerationFailure.QUOTA_EXHAUSTED: "The answer provider's quota is used up",
    GenerationFailure.TIMEOUT: "The answer provider did not answer in time",
    GenerationFailure.UNREACHABLE: "Could not reach the answer provider",
    GenerationFailure.PROVIDER_ERROR: "The answer provider failed",
    GenerationFailure.PROVIDER_OVERLOADED: "The answer provider is overloaded or failing (server error)",
    GenerationFailure.EMPTY_RESPONSE: "The answer provider returned an empty answer",
    GenerationFailure.TRUNCATED: "The answer provider's answer was cut short",
    GenerationFailure.BLOCKED: "The answer provider blocked the answer",
    GenerationFailure.REFUSED: "The answer model refused to answer",
    GenerationFailure.INVALID_SCHEMA: "The answer provider returned an answer that does not follow the schema",
    GenerationFailure.COST_CAP: "The estimated cost of the answer is above the per-question cap",
    GenerationFailure.TIME_BUDGET: "The time budget of the consultation ran out",
}


class GenerationUnavailableError(DomainError):
    """The answer could not be written. The consultation degrades (abstains with the sources found)."""

    code = "generation_unavailable"

    def __init__(self, failure: GenerationFailure) -> None:
        if not isinstance(failure, GenerationFailure):
            raise TypeError("GenerationUnavailableError takes a GenerationFailure, never free text")
        super().__init__(_GENERATION_MESSAGES[failure])
        self.failure = failure


class ConsultationBusyError(DomainError):
    code = "consultation_busy"

    def __init__(self) -> None:
        super().__init__("Hay muchas consultas en curso. Inténtelo de nuevo en unos segundos.")


class RateLimitedError(DomainError):
    code = "rate_limited"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            f"Hizo demasiadas consultas seguidas. Inténtelo de nuevo en {retry_after_seconds} segundos."
        )
        self.retry_after_seconds = retry_after_seconds


class DailyCapReachedError(DomainError):
    code = "daily_cap_reached"

    def __init__(self) -> None:
        super().__init__(
            "Se alcanzó el límite diario de consultas del asistente. Inténtelo mañana o busque por referencia."
        )


class HistoryProblem(StrEnum):
    TOO_MANY_TURNS = "too_many_turns"
    QUESTION_EMPTY = "question_empty"
    QUESTION_TOO_LONG = "question_too_long"
    CONCLUSION_TOO_LONG = "conclusion_too_long"


_HISTORY_MESSAGES = {
    HistoryProblem.TOO_MANY_TURNS: "La conversación previa puede tener como máximo 3 turnos.",
    HistoryProblem.QUESTION_EMPTY: "Una pregunta de la conversación previa está vacía.",
    HistoryProblem.QUESTION_TOO_LONG: "Una pregunta de la conversación previa supera los 600 caracteres.",
    HistoryProblem.CONCLUSION_TOO_LONG: "Una conclusión de la conversación previa supera los 1.200 caracteres.",
}


class HistoryInvalidError(DomainError):
    """The conversation the browser sent does not fit the limits (spec 006, FR-001). Never repeats it."""

    code = "history_invalid"

    def __init__(self, problem: HistoryProblem) -> None:
        if not isinstance(problem, HistoryProblem):
            raise TypeError("HistoryInvalidError takes a HistoryProblem, never free text")
        super().__init__(_HISTORY_MESSAGES[problem])
        self.problem = problem


class FeedbackProblem(StrEnum):
    REASON_REQUIRED = "reason_required"
    REASON_NOT_ALLOWED = "reason_not_allowed"
    REASON_DOES_NOT_FIT = "reason_does_not_fit"


_FEEDBACK_MESSAGES = {
    FeedbackProblem.REASON_REQUIRED: "Elija un motivo para el voto negativo.",
    FeedbackProblem.REASON_NOT_ALLOWED: "Un voto positivo no lleva motivo.",
    FeedbackProblem.REASON_DOES_NOT_FIT: "Ese motivo no corresponde a este resultado.",
}


class FeedbackInvalidError(DomainError):
    code = "feedback_invalid"

    def __init__(self, problem: FeedbackProblem) -> None:
        if not isinstance(problem, FeedbackProblem):
            raise TypeError("FeedbackInvalidError takes a FeedbackProblem, never free text")
        super().__init__(_FEEDBACK_MESSAGES[problem])
        self.problem = problem


class ReceiptInvalidError(DomainError):
    """The vote's receipt was not issued by this server, was altered or is malformed."""

    code = "receipt_invalid"

    def __init__(self) -> None:
        super().__init__(
            "No se pudo registrar el voto: la respuesta no se reconoce. Vuelva a preguntar."
        )


class ReceiptExpiredError(DomainError):
    code = "receipt_expired"

    def __init__(self) -> None:
        super().__init__("Ya no se puede votar esta respuesta: pasaron más de 24 horas.")


class FeedbackRateLimitedError(DomainError):
    code = "feedback_rate_limited"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            f"Registró demasiados votos seguidos. Inténtelo de nuevo en {retry_after_seconds} segundos."
        )
        self.retry_after_seconds = retry_after_seconds
