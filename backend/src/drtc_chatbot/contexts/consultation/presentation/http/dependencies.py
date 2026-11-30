"""FastAPI dependency that hands the router the consultation use case."""

from typing import Annotated, Protocol, cast

from fastapi import Depends, Request

from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion


class ConsultationUseCases(Protocol):
    @property
    def ask_question(self) -> AskQuestion: ...


def get_consultation(request: Request) -> ConsultationUseCases:
    return cast(ConsultationUseCases, request.app.state.consultation)


Consultation = Annotated[ConsultationUseCases, Depends(get_consultation)]
