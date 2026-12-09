"""The three real norms on the THROWAWAY test database, for the browser tests and the stream captures.

No network, no key and no cost: vectors come from the offline fake provider and answers from the offline demo
generator. It EMPTIES the database it is given, so it refuses one that is not named like a test database, and it
must not run while the test suite is using the same database.
"""

import os

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from drtc_chatbot.bootstrap.container import Container
from drtc_chatbot.bootstrap.settings import Settings
from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion
from drtc_chatbot.contexts.consultation.application.evidence_pack import EvidencePackBuilder
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.contexts.consultation.application.ports import (
    AnswerGenerator,
    EvidenceRetriever,
    QueryAnalyzer,
)
from drtc_chatbot.contexts.consultation.domain.abstention import AbstentionPolicy
from drtc_chatbot.contexts.consultation.domain.feedback import FeedbackReceipts
from drtc_chatbot.contexts.consultation.infrastructure.retrieval_evidence import RetrievalEvidence
from drtc_chatbot.contexts.retrieval.api import SearchMode
from drtc_chatbot.shared_kernel.application import Actor, ActorKind
from tests.conftest import BACKEND_ROOT, assert_disposable_database, make_settings
from tests.e2e.conftest import ingest_everything

ACTOR = Actor("demo", ActorKind.SERVICE)
# The receipts of the votes in the demo and the captures: a fixed made-up secret, never a real one.
DEMO_RECEIPTS = FeedbackReceipts(b"demo-secret-for-tests-only-0123456789")


def test_database_url() -> str:
    url = os.environ.get("DRTC_TEST_DATABASE_URL")
    if not url:
        raise SystemExit(
            "Set DRTC_TEST_DATABASE_URL (run `make test-db` and export what it prints)."
        )
    return assert_disposable_database(url)


def migrate_and_empty(url: str) -> None:
    """Alembic runs its own event loop, so this must be called BEFORE ``asyncio.run``."""
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    engine = create_engine(url)
    with engine.begin() as connection:
        names = ", ".join(
            f'"{name}"'
            for name in connection.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            ).scalars()
        )
        if names:
            connection.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    engine.dispose()


async def load_corpus(url: str) -> None:
    await ingest_everything(url)


def settings_for(url: str, *, embedding_provider: str) -> Settings:
    return make_settings(
        database_url=url,
        catalog_backend="database",
        ingestion_approval_policy="manual",
        embedding_provider=embedding_provider,
        log_level="WARNING",
    )


async def index(container: Container, *, vectors: bool) -> None:
    await container.retrieval_cli.build_index.execute(ACTOR)
    if vectors and container.retrieval_cli.embed_passages is not None:
        await container.retrieval_cli.embed_passages.run()


def evidence(container: Container, mode: SearchMode = SearchMode.HYBRID) -> RetrievalEvidence:
    return RetrievalEvidence(
        container.retrieval.search_passages, container.legal_corpus.get_reading_unit, mode=mode
    )


def consultation(
    retriever: EvidenceRetriever,
    generator: AnswerGenerator | None,
    analyzer: QueryAnalyzer | None = None,
) -> AskQuestion:
    import time  # noqa: PLC0415 - only needed here

    return AskQuestion(
        retriever=retriever,
        generator=generator,
        pack_builder=EvidencePackBuilder(max_chars=24_000),
        policy=AbstentionPolicy(),
        limits=ConsultationLimits(
            LimitSettings(4, 1000, 1000, 0.10, 5.0), monotonic=time.monotonic
        ),
        analyzer=analyzer,
        receipts=DEMO_RECEIPTS,
    )
