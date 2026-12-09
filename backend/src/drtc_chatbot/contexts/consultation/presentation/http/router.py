"""HTTP routes of the consultation: POST /api/v1/consultations (the final result in one response)."""

import asyncio
import contextlib
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.sse import EventSourceResponse

from drtc_chatbot.contexts.consultation.application.dto import (
    TERMINAL_EVENTS,
    AbstentionEvent,
    AnswerEvent,
    ConsultationEvent,
)
from drtc_chatbot.contexts.consultation.domain.feedback import FeedbackReason, Rating
from drtc_chatbot.contexts.consultation.presentation.http.dependencies import (
    Consultation,
    PreparedQuestion,
)
from drtc_chatbot.contexts.consultation.presentation.http.schemas import (
    ConsultationEventOut,
    ConsultationIn,
    ConsultationOut,
    FeedbackIn,
    FeedbackOut,
    to_event_out,
)
from drtc_chatbot.shared_kernel.presentation.http import CurrentActor

router = APIRouter(prefix="/consultations", tags=["Consultas con respuesta"])

_CLIENT_CLOSED_REQUEST = 499  # nobody reads it: the client is gone
_DISCONNECT_POLL_SECONDS = 0.25

_PROBLEMS: dict[int | str, dict[str, Any]] = {
    422: {
        "description": (
            "La pregunta está vacía o supera los 600 caracteres (`question_invalid`), o la conversación "
            "previa no respeta sus límites (`history_invalid`). Nunca se repite el texto."
        )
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
    stream = use_cases.ask_question.execute(
        actor, body.question, history=body.history_pairs(), standalone=body.standalone
    )
    event = await last_event(stream, request)
    request_id = getattr(request.state, "request_id", None)
    if event is None:
        return Response(status_code=_CLIENT_CLOSED_REQUEST)
    if isinstance(event, AnswerEvent | AbstentionEvent):
        return ConsultationOut.from_result(event.result, request_id)
    assert isinstance(event, TERMINAL_EVENTS)  # noqa: S101 - the error terminal event
    raise RuntimeError("The consultation ended in an unexpected error")


@router.post(
    "/feedback",
    response_model=FeedbackOut,
    summary="Votar un resultado (👍 / 👎 con motivo)",
    description=(
        "Registra un voto sobre una respuesta o una abstención, con el comprobante `feedback.receipt` que "
        "trajo ese resultado. Se guardan el voto, el motivo y los datos técnicos del comprobante (resultado, "
        "proveedor, modelo); **nunca** la pregunta ni la respuesta. Votar otra vez reemplaza el voto. El "
        "comprobante vence a las 24 horas."
    ),
    responses={
        422: {
            "description": (
                "`receipt_invalid` (comprobante alterado o ajeno), `receipt_expired` o `feedback_invalid` "
                "(👎 sin motivo, 👍 con motivo, o un motivo que no corresponde al resultado)."
            )
        },
        429: {"description": "`feedback_rate_limited` (con `Retry-After`)."},
        503: {"description": "Los votos no están disponibles en este servidor."},
    },
)
async def vote(body: FeedbackIn, actor: CurrentActor, use_cases: Consultation) -> FeedbackOut:
    record = use_cases.record_feedback
    if record is None:
        raise HTTPException(status_code=503, detail="Los votos no están disponibles.")
    recorded = await record.execute(
        actor,
        body.receipt,
        Rating(body.rating),
        FeedbackReason(body.reason) if body.reason else None,
    )
    return FeedbackOut(
        rating=recorded.rating.value,
        reason=recorded.reason.value if recorded.reason else None,
        changeable_until=recorded.changeable_until,
    )


@router.post(
    "/stream",
    response_class=EventSourceResponse,
    summary="Preguntar con avance por etapas (SSE)",
    description=(
        "Mismo resultado que `POST /consultations`, pero con avance: cada evento es una línea `data:` con un "
        "JSON que lleva `type` (`stage`, `understanding`, `sources`, `answer`, `abstention` o `error`). "
        "En una pregunta de seguimiento, `understanding` dice con qué pregunta completa se buscará. Orden: etapas y "
        "`sources` (solo citas, antes de redactar) y **exactamente un** evento final. La respuesta no se "
        "transmite por palabras: se revela completa y ya validada. Cerrar la conexión cancela el trabajo y la "
        "llamada al proveedor. Una pregunta inválida o un límite excedido se responden como error HTTP normal "
        "(422, 429), antes de abrir el flujo."
    ),
    responses=_PROBLEMS,
)
async def consult_stream(
    request: Request, actor: CurrentActor, use_cases: Consultation, question: PreparedQuestion
) -> AsyncIterable[ConsultationEventOut]:
    request_id = getattr(request.state, "request_id", None)
    stream = use_cases.ask_question.run(actor, question)
    try:
        async for event in stream:
            yield to_event_out(event, request_id)
    finally:
        await stream.aclose()  # a client that leaves cancels the provider call and returns the slot
