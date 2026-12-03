"""The composition root builds what the command line and the web ask for (no database, no network).

The command line's use cases are wired by hand: a change of signature there is not seen by mypy in the tests
nor by the fakes, only by the database tests. This builds the real container and calls them.
"""

import pytest

from drtc_chatbot.bootstrap.container import build_container
from tests.conftest import make_settings

GEMINI = "gemini-test-NOT-A-REAL-KEY-0123456789"  # a fake key


async def test_the_command_line_module_answers_the_calls_the_gate_and_the_cli_make() -> None:
    container = build_container(make_settings(embedding_provider="fake"))
    module = container.consultation_cli

    assert module.evaluation("oracle", "lexical") is not None  # the form the CI gate uses
    assert module.evaluation("real", "hybrid", cache=True) is not None
    assert module.describe("oracle") is not None
    assert module.describe("real") is None  # no answer provider configured
    assert module.ask("fake") is not None
    assert module.search_send(["¿pregunta?"]) is None  # the fake vectors never leave the server
    await container.aclose()


@pytest.mark.spec("005-FR-042")
async def test_an_external_search_by_meaning_is_described_before_anything_is_sent() -> None:
    container = build_container(make_settings(embedding_provider="gemini", gemini_api_key=GEMINI))

    send = container.consultation_cli.search_send(["a" * 60, "b" * 30])

    assert send is not None
    assert send.model == "gemini-embedding-2"
    assert send.tokens == 30  # 90 characters at three per token, an upper bound
    assert send.cost_usd is not None
    assert send.cost_usd > 0
    assert "Google puede usar" in (send.data_notice or "")
    await container.aclose()


async def test_a_consultation_waits_longer_for_the_vector_than_the_search_page() -> None:
    container = build_container(make_settings(embedding_provider="fake"))

    page = container.retrieval.search_passages
    consultation = container.consultation.ask_question._retriever._search  # type: ignore[attr-defined]

    assert page._timeout == 3.0
    assert consultation._timeout == 8.0
    assert consultation is not page
    await container.aclose()
