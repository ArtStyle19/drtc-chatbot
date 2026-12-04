"""FastAPI dependency that hands the router the consultation use case."""

from typing import Annotated, Protocol, cast

from fastapi import Depends, Request

from drtc_chatbot.contexts.consultation.application.ask_question import (
    AskQuestion,
    PreparedConsultation,
)
from drtc_chatbot.contexts.consultation.application.record_feedback import RecordFeedback
from drtc_chatbot.contexts.consultation.presentation.http.schemas import ConsultationIn
from drtc_chatbot.shared_kernel.presentation.http import CurrentActor


class ConsultationUseCases(Protocol):
    @property
    def ask_question(self) -> AskQuestion: ...
    @property
    def record_feedback(self) -> RecordFeedback | None: ...


def get_consultation(request: Request) -> ConsultationUseCases:
    return cast(ConsultationUseCases, request.app.state.consultation)


Consultation = Annotated[ConsultationUseCases, Depends(get_consultation)]


def prepared_question(
    body: ConsultationIn, actor: CurrentActor, use_cases: Consultation
) -> PreparedConsultation:
    """Validates the question and applies the limits BEFORE any stream opens.

    A dependency runs before the response starts, so a refusal is an ordinary HTTP error (422, 429) answered by
    the usual handlers; inside an open stream it could only vanish.
    """
    return use_cases.ask_question.prepare(
        actor, body.question, history=body.history_pairs(), standalone=body.standalone
    )


PreparedQuestion = Annotated[PreparedConsultation, Depends(prepared_question)]
