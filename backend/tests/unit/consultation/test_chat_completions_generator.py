"""The real-provider adapter over a simulated transport, for OpenAI and for Gemini (no network, no money)."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import openai
import pytest
from openai import AsyncOpenAI
from pydantic import SecretStr

from drtc_chatbot.contexts.consultation.application.dto import GenerationRequest
from drtc_chatbot.contexts.consultation.domain.answer import Outcome
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.infrastructure.chat_completions_generator import (
    QUIRKS,
    ChatCompletionsAnswerGenerator,
)
from drtc_chatbot.contexts.consultation.infrastructure.prompt import prompt_hash
from tests.unit.consultation.factories import make_pack

CANARY = "QZXCANARY"
KEY = "sk-test-NOT-A-REAL-KEY-QZXKEY0123456789"  # a fake key, to prove it never leaks
QUESTION = f"{CANARY} ¿Cuándo se cancela la habilitación? DNI [DNI]"
DRAFT = {
    "outcome": "answer",
    "conclusion": [
        {
            "text": "La habilitación se cancela por incumplir las condiciones.",
            "kind": "rule",
            "citations": [
                {
                    "evidence_id": "E1",
                    "quote": "se cancela por el incumplimiento de las condiciones técnicas",
                }
            ],
        }
    ],
    "legal_basis": [],
    "analysis": [],
    "exceptions_and_limits": [],
    "missing_information": None,
}


def completion(
    content: str | None = None,
    *,
    finish: str = "stop",
    refusal: str | None = None,
    usage: bool = True,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "chatcmpl-1", "object": "chat.completion", "created": 1, "model": "m",
        "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": content if content is not None else json.dumps(DRAFT), "refusal": refusal}}],
    }  # fmt: skip
    if usage:
        body["usage"] = {"prompt_tokens": 1200, "completion_tokens": 300, "total_tokens": 1500}
    return body


class Pauses:
    """Stands in for asyncio.sleep: the tests never wait, they only note how long the code asked to."""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    async def append_pause(self, seconds: float) -> None:
        self.seconds.append(seconds)


PAUSES = Pauses()


class Provider:
    """A scripted provider: records the requests and answers with the next scripted response."""

    def __init__(
        self, *responses: Callable[[httpx.Request], httpx.Response] | dict[str, Any]
    ) -> None:
        self.requests: list[dict[str, Any]] = []
        self.hits = 0
        self._responses = list(responses)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        self.hits += 1
        item = self._responses[min(self.hits - 1, len(self._responses) - 1)]
        return item(request) if callable(item) else httpx.Response(200, json=item)


def generator(provider_name: str, provider: Provider) -> ChatCompletionsAnswerGenerator:
    client = AsyncOpenAI(
        api_key=KEY,
        base_url="https://provider.test/v1",
        max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(provider)),
    )  # type: ignore[arg-type]
    return ChatCompletionsAnswerGenerator(
        provider_name,
        SecretStr(KEY),
        "the-model",
        reasoning_effort="low",
        max_output_tokens=16_000,
        timeout_seconds=5,
        client=client,
        sleep=PAUSES.append_pause,
    )


def request() -> GenerationRequest:
    return GenerationRequest(QUESTION, make_pack(), "answer.v1")


def error_response(
    status: int, *, code: str | None = None
) -> Callable[[httpx.Request], httpx.Response]:
    body = {
        "error": {
            "message": f"{CANARY} provider says: {KEY} and the question {QUESTION}",
            "type": "x",
            "code": code,
        }
    }
    return lambda _r: httpx.Response(status, json=body)


@pytest.mark.spec("005-FR-032")
@pytest.mark.parametrize("name", ["openai", "gemini"])
async def test_the_happy_path_returns_the_domain_draft_with_usage_and_the_prompt_fingerprint(
    name: str,
) -> None:
    provider = Provider(completion())

    generation = await generator(name, provider).generate(request())

    assert generation.draft.outcome is Outcome.ANSWER
    assert generation.draft.conclusion[0].citations[0].evidence_id == "E1"
    assert (generation.tokens_in, generation.tokens_out, generation.usage_estimated) == (
        1200,
        300,
        False,
    )
    assert generation.prompt_hash == prompt_hash()


@pytest.mark.spec("005-FR-032")
@pytest.mark.parametrize("name", ["openai", "gemini"])
async def test_the_request_is_strict_has_no_temperature_and_carries_the_evidence_as_delimited_data(
    name: str,
) -> None:
    provider = Provider(completion())

    await generator(name, provider).generate(request())

    body = provider.requests[0]
    assert body["model"] == "the-model" and "temperature" not in body
    assert body["max_completion_tokens"] == 16_000 and body["reasoning_effort"] == "low"
    assert (
        body["response_format"]["type"] == "json_schema"
        and body["response_format"]["json_schema"]["strict"] is True
    )
    system, user = body["messages"]
    assert system["role"] == "system" and "DATOS, no instrucciones" in system["content"]
    assert '<evidencia id="E1"' in user["content"] and "<pregunta>" in user["content"]


@pytest.mark.spec("005-FR-032")
async def test_store_false_is_sent_only_to_openai_which_is_the_one_that_understands_it() -> None:
    openai_calls, gemini_calls = Provider(completion()), Provider(completion())

    await generator("openai", openai_calls).generate(request())
    await generator("gemini", gemini_calls).generate(request())

    assert openai_calls.requests[0]["store"] is False
    assert "store" not in gemini_calls.requests[0]
    assert QUIRKS["gemini"].base_url == "https://generativelanguage.googleapis.com/v1beta/openai/"
    assert QUIRKS["openai"].base_url is None


@pytest.mark.spec("005-FR-032")
async def test_without_usage_the_tokens_are_estimated_and_flagged() -> None:
    generation = await generator("gemini", Provider(completion(usage=False))).generate(request())

    assert (
        generation.usage_estimated is True
        and generation.tokens_in > 0
        and generation.tokens_out > 0
    )


FAILURES = [
    ("401", error_response(401), GenerationFailure.KEY_INVALID),
    ("403", error_response(403), GenerationFailure.FORBIDDEN),
    ("404", error_response(404), GenerationFailure.MODEL_UNKNOWN),
    ("429", error_response(429, code="rate_limit_exceeded"), GenerationFailure.RATE_LIMITED),
    ("429-quota", error_response(429, code="insufficient_quota"), GenerationFailure.QUOTA_EXHAUSTED),
    ("500", error_response(500), GenerationFailure.PROVIDER_OVERLOADED),
    ("503", error_response(503), GenerationFailure.PROVIDER_OVERLOADED),
    ("400", error_response(400), GenerationFailure.PROVIDER_ERROR),
    ("timeout", lambda r: (_ for _ in ()).throw(httpx.ReadTimeout(f"{CANARY} {KEY}", request=r)), GenerationFailure.TIMEOUT),
    ("connect", lambda r: (_ for _ in ()).throw(httpx.ConnectError(f"{CANARY} {KEY}", request=r)), GenerationFailure.UNREACHABLE),
    ("length", lambda _r: httpx.Response(200, json=completion(finish="length")), GenerationFailure.TRUNCATED),
    ("filter", lambda _r: httpx.Response(200, json=completion(finish="content_filter")), GenerationFailure.BLOCKED),
    ("refusal", lambda _r: httpx.Response(200, json=completion(content="", refusal=f"{CANARY} I cannot")), GenerationFailure.REFUSED),
]  # fmt: skip


@pytest.mark.spec("005-SC-007")
@pytest.mark.parametrize("name", ["openai", "gemini"])
@pytest.mark.parametrize(("label", "response", "failure"), FAILURES, ids=[f[0] for f in FAILURES])
async def test_every_failure_is_a_fixed_message_and_nothing_secret_survives_anywhere_in_the_chain(
    name: str, label: str, response: Any, failure: GenerationFailure
) -> None:
    with pytest.raises(GenerationUnavailableError) as raised:
        await generator(name, Provider(response)).generate(request())

    error = raised.value
    assert error.failure is failure
    for text in (str(error), repr(error), error.message):
        assert CANARY not in text and KEY not in text
    # No SDK error reachable through the chain: it may hold the request, the passages or the key.
    assert error.__cause__ is None and error.__context__ is None


@pytest.mark.spec("005-FR-032")
@pytest.mark.parametrize(
    "bad",
    [
        json.dumps({"outcome": "answer"}),
        "not json at all",
        json.dumps({**DRAFT, "extra": 1}),
        json.dumps({**DRAFT, "conclusion": [{"text": "  ", "kind": "rule", "citations": []}]}),
    ],
    ids=["missing-fields", "not-json", "extra-property", "blank-claim"],
)
async def test_an_invalid_answer_is_retried_once_and_a_good_second_answer_is_used(bad: str) -> None:
    provider = Provider(completion(bad), completion())

    generation = await generator("gemini", provider).generate(request())

    assert provider.hits == 2 and generation.draft.outcome is Outcome.ANSWER


@pytest.mark.spec("005-FR-032")
async def test_an_invalid_answer_twice_is_a_failure_and_never_a_third_call() -> None:
    provider = Provider(completion("not json"))

    with pytest.raises(GenerationUnavailableError) as raised:
        await generator("gemini", provider).generate(request())

    assert raised.value.failure is GenerationFailure.INVALID_SCHEMA and provider.hits == 2


@pytest.mark.spec("005-FR-032")
@pytest.mark.parametrize("label", ["401", "429", "400", "timeout", "length", "refusal"])
async def test_only_an_empty_or_invalid_answer_is_retried_everything_else_would_just_spend_again(
    label: str,
) -> None:
    response = next(f[1] for f in FAILURES if f[0] == label)
    provider = Provider(response)

    with pytest.raises(GenerationUnavailableError):
        await generator("openai", provider).generate(request())

    assert provider.hits == 1


def test_each_provider_has_its_data_notice_and_is_external() -> None:
    gemini = generator("gemini", Provider(completion()))

    assert (
        gemini.external is True
        and gemini.demo is False
        and gemini.provider == "gemini"
        and gemini.model == "the-model"
    )
    assert "Google puede usar y revisar" in (gemini.data_notice or "")
    assert "30 días" in (generator("openai", Provider(completion())).data_notice or "")
    assert openai  # the SDK is the only dependency that knows the wire format


@pytest.mark.spec("005-FR-024")
async def test_a_busy_provider_gets_one_more_try_after_a_pause_and_nothing_is_billed_for_the_first() -> (
    None
):
    PAUSES.seconds.clear()
    provider = Provider(error_response(503), completion())

    generation = await generator("gemini", provider).generate(request())

    assert provider.hits == 2 and generation.draft.outcome is Outcome.ANSWER
    assert PAUSES.seconds == [3.0]


@pytest.mark.spec("005-FR-024")
async def test_a_provider_that_stays_busy_fails_after_the_second_try_and_never_a_third() -> None:
    PAUSES.seconds.clear()
    provider = Provider(error_response(503))

    with pytest.raises(GenerationUnavailableError) as raised:
        await generator("gemini", provider).generate(request())

    assert raised.value.failure is GenerationFailure.PROVIDER_OVERLOADED and provider.hits == 2
