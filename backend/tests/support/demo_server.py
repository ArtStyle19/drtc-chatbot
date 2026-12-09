"""A real backend with the demo generator, optionally slow, so that the stages can be seen arriving.

    make test-db   # and export the DRTC_TEST_DATABASE_URL it prints
    cd backend && uv run python -m tests.support.demo_server --port 8010 --delay 3

Used by the "real backend" block of ``frontend/e2e/consultation.spec.ts`` (``E2E_REAL_API=1``).
"""

import argparse
import asyncio
import time

import uvicorn
from sqlalchemy.ext.asyncio import async_sessionmaker

from drtc_chatbot.bootstrap.container import ConsultationModule
from drtc_chatbot.contexts.consultation.application.dto import Generation, GenerationRequest
from drtc_chatbot.contexts.consultation.application.record_feedback import (
    FeedbackRate,
    FeedbackReport,
    RecordFeedback,
)
from drtc_chatbot.contexts.consultation.infrastructure.fake_analyzers import ContextJoiningAnalyzer
from drtc_chatbot.contexts.consultation.infrastructure.fake_generators import (
    ExtractiveAnswerGenerator,
)
from drtc_chatbot.contexts.consultation.infrastructure.sql_feedback import SqlFeedbackStore
from drtc_chatbot.entrypoints.http.app import create_app
from tests.support import consultation_stack as stack


class SlowDemo(ExtractiveAnswerGenerator):
    def __init__(self, delay_seconds: float) -> None:
        self._delay = delay_seconds

    async def generate(self, request: GenerationRequest) -> Generation:
        await asyncio.sleep(self._delay)
        return await super().generate(request)


async def serve(url: str, port: int, delay: float) -> None:
    await stack.load_corpus(url)
    app = create_app(stack.settings_for(url, embedding_provider="fake"))
    container = app.state.container
    await stack.index(container, vectors=True)
    votes = SqlFeedbackStore(async_sessionmaker(container.engine, expire_on_commit=False))
    app.state.consultation = ConsultationModule(
        ask_question=stack.consultation(
            stack.evidence(container), SlowDemo(delay), ContextJoiningAnalyzer()
        ),
        record_feedback=RecordFeedback(
            votes,
            stack.DEMO_RECEIPTS,
            FeedbackRate(100, monotonic=time.monotonic),
            now=container.clock.now,
        ),
        feedback_report=FeedbackReport(votes),
    )
    print(f"Demo backend ready on http://127.0.0.1:{port} (answers take {delay:g} s)", flush=True)
    await uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    ).serve()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--delay", type=float, default=3.0)
    arguments = parser.parse_args()
    url = stack.test_database_url()
    stack.migrate_and_empty(url)
    asyncio.run(serve(url, arguments.port, arguments.delay))


if __name__ == "__main__":
    main()
