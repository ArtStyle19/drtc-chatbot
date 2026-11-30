"""HTTP routes of the consultation: POST /api/v1/consultations (the final result in one response)."""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request, Response

from drtc_chatbot.contexts.consultation.application.dto import (
    TERMINAL_EVENTS,
    AbstentionEvent,
    AnswerEvent,
    ConsultationEvent,
)
from drtc_chatbot.contexts.consultation.presentation.http.dependencies import Consultation
from drtc_chatbot.contexts.consultation.presentation.http.schemas import (
    ConsultationIn,
    ConsultationOut,
)
from drtc_chatbot.shared_kernel.presentation.http import CurrentActor

router = APIRouter(prefix="/consultations", tags=["Consultas con respuesta"])

_CLIENT_CLOSED_REQUEST = 499  # nobody reads it: the client is gone
_DISCONNECT_POLL_SECONDS = 0.25

_PROBLEMS: dict[int | str, dict[str, Any]] = {
    422: {
        "description": "La pregunta está vacía o supera los 600 caracteres (`question_invalid`)."
    },
    429: {
        "description": (
            "Demasiadas consultas: `consultation_busy`, `rate_limited` (con `Retry-After`) o "
            "`daily_cap_reached`."
        )
    },
}


async def _until_disconnected(request: Request) -> None:
    # Starlette offers no wait-for-disconnect primitive for a request that has already been read.
    while not await request.is_disconnected():  # noqa: ASYNC110
        await asyncio.sleep(_DISCONNECT_POLL_SECONDS)


async def last_event(
    stream: AsyncIterator[ConsultationEvent], request: Request
) -> ConsultationEvent | None:
    """Consumes the consultation and returns its terminal event; None if the client left first.

    A person who closes the page cancels the work, including the call to the provider that costs money.
    """
    final: ConsultationEvent | None = None

    async def drain() -> None:
        nonlocal final
        async for event in stream:
            final = event

    worker = asyncio.create_task(drain())
    watcher = asyncio.create_task(_until_disconnected(request))
    try:
        await asyncio.wait({worker, watcher}, return_when=asyncio.FIRST_COMPLETED)
        if not worker.done():
            return None
        worker.result()  # re-raises the domain errors (422, 429) so the handlers answer them
        return final
    finally:
        for task in (worker, watcher):
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.gather(worker, watcher, return_exceptions=True)
        aclose = getattr(stream, "aclose", None)
        if aclose is not None:
            await aclose()


@router.post(
    "",
    response_model=ConsultationOut,
    summary="Preguntar y recibir una respuesta con citas validadas",
    description=(
        "Una pregunta, una respuesta redactada a partir de las tres normas cargadas, con cada afirmación "
        "respaldada por una cita que el servidor comprobó contra el texto; o una **abstención** con su "
        "causa. Una abstención **no es un error**: responde 200. Los datos personales estructurados (DNI, "
        "RUC, teléfonos, correos, placas) se ocultan antes de buscar y antes de enviar nada a un "
        "proveedor; los nombres no se pueden ocultar. El texto de la pregunta y de la respuesta no se "
        "guarda ni se registra. **Herramienta orientativa: no es opinión legal oficial.**"
    ),
    responses=_PROBLEMS,
)
async def consult(
    body: ConsultationIn, request: Request, actor: CurrentActor, use_cases: Consultation
) -> ConsultationOut | Response:
    stream = use_cases.ask_question.execute(actor, body.question)
    event = await last_event(stream, request)
    request_id = getattr(request.state, "request_id", None)
    if event is None:
        return Response(status_code=_CLIENT_CLOSED_REQUEST)
    if isinstance(event, AnswerEvent | AbstentionEvent):
        return ConsultationOut.from_result(event.result, request_id)
    assert isinstance(event, TERMINAL_EVENTS)  # noqa: S101 - the error terminal event
    raise RuntimeError("The consultation ended in an unexpected error")
