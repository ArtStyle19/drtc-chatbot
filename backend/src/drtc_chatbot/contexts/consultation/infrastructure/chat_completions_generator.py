"""AnswerGenerator over Chat Completions: ONE adapter for OpenAI and Gemini (its OpenAI-compatible endpoint).

* The model proposes a JSON with a STRICT schema; the server decides what survives (``CitationValidator``).
* Every failure becomes a ``GenerationUnavailableError`` with a FIXED message, raised ``from None``: an SDK or
  validation error may repeat the request (the question, the passages) or the key, and the cause chain must not
  carry them anywhere (constitution VI). Only the exception's class and numeric code are ever read.
* ``temperature`` is not sent (reasoning models refuse it); ``max_completion_tokens`` includes the reasoning.
* One bounded retry, and only for an answer that is empty or invalid: everything else would just spend again.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import cast

import openai
import pydantic
from openai import AsyncOpenAI
from openai.types.chat import ParsedChatCompletion
from pydantic import SecretStr

from drtc_chatbot.contexts.consultation.application.dto import Generation, GenerationRequest
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.domain.pricing import estimate_tokens
from drtc_chatbot.contexts.consultation.infrastructure.answer_schema import AnswerSchema
from drtc_chatbot.contexts.consultation.infrastructure.prompt import (
    prompt_hash,
    render_user_message,
    system_prompt,
)
from drtc_chatbot.shared_kernel.domain import InvariantViolationError

# An empty or invalid answer is often not repeated, and a 5xx (a busy provider) was not processed nor billed:
# those two are worth ONE more try. Everything else (401, 429, a refusal, a cut answer) would spend again.
_RETRYABLE = frozenset(
    {
        GenerationFailure.EMPTY_RESPONSE,
        GenerationFailure.INVALID_SCHEMA,
        GenerationFailure.PROVIDER_OVERLOADED,
    }
)
_RETRY_PAUSE_SECONDS = 3.0
_SERVER_ERROR = 500
_QUOTA_CODES = frozenset({"insufficient_quota", "RESOURCE_EXHAUSTED"})


@dataclass(frozen=True, slots=True)
class ProviderQuirks:
    """What differs between providers behind the same protocol (everything else is shared)."""

    base_url: str | None
    send_store: bool  # only OpenAI understands ``store``: False keeps the exchange out of its logs
    data_notice: str | None


QUIRKS: dict[str, ProviderQuirks] = {
    "openai": ProviderQuirks(
        base_url=None,
        send_store=True,
        data_notice=(
            "OpenAI conserva las solicitudes hasta 30 días para detectar abusos (se envía store=false). "
            "No escriba nombres ni datos de casos reales."
        ),
    ),
    "gemini": ProviderQuirks(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        send_store=False,
        data_notice=(
            "Con el plan gratuito de Google AI, Google puede usar y revisar lo que se envíe para mejorar "
            "sus productos: envíe solo texto de normas y preguntas de prueba, sin datos personales."
        ),
    ),
}


class ChatCompletionsAnswerGenerator:
    external = True
    demo = False

    def __init__(
        self,
        provider: str,
        api_key: SecretStr,
        model: str,
        *,
        reasoning_effort: str,
        max_output_tokens: int,
        timeout_seconds: float,
        client: AsyncOpenAI | None = None,
        base_url: str | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        quirks = QUIRKS[provider]
        self._provider = provider
        self._quirks = quirks
        self._model = model
        self._effort = reasoning_effort
        self._max_tokens = max_output_tokens
        self._sleep = sleep
        self._client = client or AsyncOpenAI(
            api_key=api_key.get_secret_value(),
            base_url=base_url or quirks.base_url,
            timeout=timeout_seconds,
            max_retries=0,  # one bounded retry of our own, below; the SDK's would spend blindly
        )

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def model(self) -> str:
        return self._model

    @property
    def data_notice(self) -> str | None:
        return self._quirks.data_notice

    async def generate(self, request: GenerationRequest) -> Generation:
        started = time.perf_counter()
        first: GenerationUnavailableError | None = None
        generation: Generation | None = None
        try:
            generation = await self._once(request)
        except GenerationUnavailableError as error:
            first = error
        if (
            first is not None
        ):  # decided OUTSIDE the except block, so the second error has no context
            if first.failure not in _RETRYABLE:
                raise first
            if first.failure is GenerationFailure.PROVIDER_OVERLOADED:
                await self._sleep(_RETRY_PAUSE_SECONDS)  # a busy provider needs a moment
            generation = await self._once(request)  # the one retry
        assert generation is not None  # noqa: S101 - one of the two attempts produced it
        latency = round((time.perf_counter() - started) * 1000, 1)
        return Generation(
            draft=generation.draft,
            tokens_in=generation.tokens_in,
            tokens_out=generation.tokens_out,
            usage_estimated=generation.usage_estimated,
            latency_ms=latency,
            prompt_hash=prompt_hash(),
        )

    async def _once(self, request: GenerationRequest) -> Generation:
        system = system_prompt()
        user = render_user_message(request.question, request.evidence)
        options: dict[str, object] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": AnswerSchema,
            "max_completion_tokens": self._max_tokens,
            "reasoning_effort": self._effort,
        }
        if self._quirks.send_store:
            options["store"] = False
        failure: GenerationUnavailableError | None = None
        completion: ParsedChatCompletion[AnswerSchema] | None = None
        try:
            # The options travel as a dict (provider quirks), so the SDK cannot infer the parsed type.
            completion = cast(
                "ParsedChatCompletion[AnswerSchema]",
                await self._client.chat.completions.parse(**options),  # type: ignore[arg-type]
            )
        except GenerationUnavailableError:
            raise
        except Exception as error:
            failure = _unavailable(error)
        # Raised OUTSIDE the except block: an error raised inside it would keep the SDK's error (which may
        # repeat the question, the passages or the key) as its __context__, reachable by anything that walks it.
        if failure is not None or completion is None:
            raise failure or GenerationUnavailableError(GenerationFailure.EMPTY_RESPONSE)

        if not completion.choices:
            raise GenerationUnavailableError(GenerationFailure.EMPTY_RESPONSE)
        choice = completion.choices[0]
        message = choice.message
        if message.refusal:
            raise GenerationUnavailableError(GenerationFailure.REFUSED)
        if choice.finish_reason == "content_filter":
            raise GenerationUnavailableError(GenerationFailure.BLOCKED)
        if choice.finish_reason == "length":
            raise GenerationUnavailableError(GenerationFailure.TRUNCATED)
        parsed = message.parsed
        if parsed is None:
            raise GenerationUnavailableError(GenerationFailure.EMPTY_RESPONSE)
        try:
            draft = parsed.to_draft()
        except InvariantViolationError:
            draft = None
        if draft is None:
            raise GenerationUnavailableError(GenerationFailure.INVALID_SCHEMA)

        usage = completion.usage
        if usage is not None:
            tokens_in, tokens_out, estimated = usage.prompt_tokens, usage.completion_tokens, False
        else:  # some providers do not report usage: an upper-bound estimate, flagged as such
            tokens_in = estimate_tokens(len(system) + len(user))
            tokens_out = estimate_tokens(len(message.content or ""))
            estimated = True
        return Generation(draft, tokens_in, tokens_out, estimated, latency_ms=0.0)


def _unavailable(error: Exception) -> GenerationUnavailableError:
    """A fixed message per kind of failure. Only the class and the numeric code of the error are read."""
    if isinstance(error, openai.LengthFinishReasonError):
        return GenerationUnavailableError(GenerationFailure.TRUNCATED)
    if isinstance(error, openai.ContentFilterFinishReasonError):
        return GenerationUnavailableError(GenerationFailure.BLOCKED)
    if isinstance(error, pydantic.ValidationError):
        return GenerationUnavailableError(GenerationFailure.INVALID_SCHEMA)
    if isinstance(error, openai.AuthenticationError):
        return GenerationUnavailableError(GenerationFailure.KEY_INVALID)
    if isinstance(error, openai.PermissionDeniedError):
        return GenerationUnavailableError(GenerationFailure.FORBIDDEN)
    if isinstance(error, openai.NotFoundError):
        return GenerationUnavailableError(GenerationFailure.MODEL_UNKNOWN)
    if isinstance(error, openai.RateLimitError):
        code = getattr(error, "code", None)
        quota = isinstance(code, str) and code in _QUOTA_CODES
        return GenerationUnavailableError(
            GenerationFailure.QUOTA_EXHAUSTED if quota else GenerationFailure.RATE_LIMITED
        )
    if isinstance(error, openai.APITimeoutError):
        return GenerationUnavailableError(GenerationFailure.TIMEOUT)
    if isinstance(error, openai.APIConnectionError):
        return GenerationUnavailableError(GenerationFailure.UNREACHABLE)
    if isinstance(error, openai.APIStatusError) and error.status_code >= _SERVER_ERROR:
        return GenerationUnavailableError(GenerationFailure.PROVIDER_OVERLOADED)
    return GenerationUnavailableError(GenerationFailure.PROVIDER_ERROR)
