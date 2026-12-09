"""Closing the connection cancels the work and the call to the provider, on BOTH routes (FR-031).

A real server on a real socket (no database): an in-process transport cannot disconnect, so only this proves
that a person who closes the page stops what is being paid for and returns the slot.
"""

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn

from drtc_chatbot.bootstrap.container import ConsultationModule
from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.entrypoints.http.app import create_app
from tests.conftest import make_settings
from tests.unit.consultation.fakes import SpyGenerator, SpyRetriever, build
from tests.unit.consultation.test_ask_question import honest_draft

STREAM = "/api/v1/consultations/stream"
WHOLE = "/api/v1/consultations"
QUESTION = {"question": "¿Cuándo se cancela la habilitación?"}


async def eventually(condition: Callable[[], object], seconds: float = 5.0) -> None:
    # Polled on purpose: what is awaited is the state of another task's spies, there is no event to wait on.
    async with asyncio.timeout(seconds):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.02)


@asynccontextmanager
async def real_server(use_case: AskQuestion) -> AsyncIterator[str]:
    app = create_app(make_settings())
    app.state.consultation = ConsultationModule(ask_question=use_case)
    config = uvicorn.Config(
        app, host="127.0.0.1", port=0, log_level="warning", timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        await eventually(lambda: server.started)
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        await task


def slow_consultation() -> tuple[AskQuestion, SpyGenerator, ConsultationLimits]:
    generator = SpyGenerator(draft=honest_draft(), delay=30.0)
    limits = ConsultationLimits(LimitSettings(1, 100, 100, 0.10, 5.0), monotonic=time.monotonic)
    return build(SpyRetriever(), generator, limits=limits), generator, limits


@pytest.mark.spec("005-FR-031")
async def test_leaving_the_stream_while_the_answer_is_drafted_cancels_the_provider_and_frees_the_slot() -> (
    None
):
    use_case, generator, limits = slow_consultation()

    async with real_server(use_case) as url, httpx.AsyncClient(base_url=url, timeout=10) as client:
        async with client.stream("POST", STREAM, json=QUESTION) as response:
            async for line in response.aiter_lines():
                if '"drafting"' in line:
                    break
            await eventually(lambda: generator.received)  # the call to the provider is in flight
            assert limits.running == 1 and not generator.cancelled
        # leaving the block without reading the rest closes the connection

        await eventually(lambda: generator.cancelled)
        await eventually(lambda: limits.running == 0)


@pytest.mark.spec("005-FR-031")
async def test_leaving_the_one_response_route_cancels_the_provider_and_frees_the_slot() -> None:
    use_case, generator, limits = slow_consultation()

    async with real_server(use_case) as url, httpx.AsyncClient(base_url=url, timeout=10) as client:
        request = asyncio.create_task(client.post(WHOLE, json=QUESTION))
        await eventually(lambda: generator.received)
        request.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await request

        await eventually(lambda: generator.cancelled)
        await eventually(lambda: limits.running == 0)
