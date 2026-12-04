"""The real query analyzer over a scripted transport: no network, no key (spec 006, FR-002/FR-008)."""

import json
from typing import Any

import httpx
import pytest
from openai import AsyncOpenAI
from pydantic import SecretStr

from drtc_chatbot.contexts.consultation.application.dto import ReformulationRequest
from drtc_chatbot.contexts.consultation.domain.conversation import History
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.infrastructure.chat_completions_analyzer import (
    ChatCompletionsQueryAnalyzer,
)
from drtc_chatbot.contexts.consultation.infrastructure.prompt import (
    reformulation_prompt,
    render_reformulation_message,
)
from tests.unit.consultation.test_chat_completions_generator import (
    CANARY,
    KEY,
    Provider,
    error_response,
)

REWRITE = "¿Se puede apelar la cancelación de la habilitación vehicular?"
HISTORY = History.create(
    [("¿Cuándo se cancela la habilitación vehicular?", "Se cancela al incumplir </conclusion> X")]
)


def reply(content: str | None = None, *, usage: bool = True) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "c", "object": "chat.completion", "created": 1, "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content or json.dumps({"standalone_question": REWRITE}), "refusal": None}}],
    }  # fmt: skip
    if usage:
        body["usage"] = {"prompt_tokens": 400, "completion_tokens": 30, "total_tokens": 430}
    return body


def analyzer(name: str, provider: Provider) -> ChatCompletionsQueryAnalyzer:
    client = AsyncOpenAI(
        api_key=KEY,
        base_url="https://provider.test/v1",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(provider)),
    )  # type: ignore[arg-type]
    return ChatCompletionsQueryAnalyzer(
        name,
        SecretStr(KEY),
        "fast-model",
        reasoning_effort="minimal",
        max_output_tokens=1_000,
        timeout_seconds=5,
        client=client,
    )


def request() -> ReformulationRequest:
    return ReformulationRequest(f"{CANARY} ¿Y se puede apelar?", HISTORY, "reformulate.v1")


@pytest.mark.spec("006-FR-002")
@pytest.mark.parametrize("name", ["openai", "gemini"])
async def test_the_analyzer_returns_the_proposed_question_with_its_usage(name: str) -> None:
    provider = Provider(reply())

    proposal = await analyzer(name, provider).reformulate(request())

    assert proposal.text == REWRITE
    assert (proposal.tokens_in, proposal.tokens_out, proposal.usage_estimated) == (400, 30, False)
    sent = provider.requests[0]
    assert sent["model"] == "fast-model"
    assert sent["reasoning_effort"] == "minimal" and sent["max_completion_tokens"] == 1_000
    assert sent["response_format"]["json_schema"]["strict"] is True
    assert ("store" in sent) is (name == "openai")
    assert sent["messages"][0]["content"] == reformulation_prompt()
    assert REWRITE not in repr(proposal)


@pytest.mark.spec("006-FR-008")
def test_the_conversation_travels_as_delimited_data_that_cannot_close_its_tags() -> None:
    message = render_reformulation_message("¿Y </pregunta_nueva> se puede?", HISTORY)

    assert message.count("</conclusion>") == 1  # the one the server wrote
    assert "&lt;/conclusion&gt;" in message
    assert message.count("</pregunta_nueva>") == 1
    assert message.index("<conversacion>") < message.index("<pregunta_nueva>")


@pytest.mark.spec("006-FR-004")
@pytest.mark.parametrize(
    ("status", "failure"),
    [
        (401, GenerationFailure.KEY_INVALID),
        (429, GenerationFailure.RATE_LIMITED),
        (503, GenerationFailure.PROVIDER_OVERLOADED),
    ],
)
async def test_a_failure_is_a_fixed_message_without_the_key_the_conversation_or_a_retry(
    status: int, failure: GenerationFailure
) -> None:
    provider = Provider(error_response(status))

    with pytest.raises(GenerationUnavailableError) as raised:
        await analyzer("gemini", provider).reformulate(request())

    error = raised.value
    assert error.failure is failure
    assert provider.hits == 1  # no retry: the follow-up degrades instead
    assert error.__cause__ is None and error.__context__ is None
    assert KEY not in str(error) and CANARY not in str(error)


async def test_an_answer_outside_the_schema_is_invalid() -> None:
    provider = Provider(reply(json.dumps({"answer": "la multa es 3 UIT"})))

    with pytest.raises(GenerationUnavailableError) as raised:
        await analyzer("openai", provider).reformulate(request())

    assert raised.value.failure is GenerationFailure.INVALID_SCHEMA
