"""AnswerGenerator over Chat Completions: ONE adapter for OpenAI and Gemini (its OpenAI-compatible endpoint).

* The model proposes a JSON with a STRICT schema; the server decides what survives (``CitationValidator``).
* The call itself (fixed error messages, no SDK error in the cause chain) is ``StructuredCall``, shared with the
  query analyzer of spec 006.
* ``temperature`` is not sent (reasoning models refuse it); ``max_completion_tokens`` includes the reasoning.
* One bounded retry, and only for an answer that is empty or invalid: everything else would just spend again.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable

from openai import AsyncOpenAI
from pydantic import SecretStr

from drtc_chatbot.contexts.consultation.application.dto import Generation, GenerationRequest
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.infrastructure.answer_schema import AnswerSchema
from drtc_chatbot.contexts.consultation.infrastructure.prompt import (
    prompt_hash,
    render_user_message,
    system_prompt,
)
from drtc_chatbot.contexts.consultation.infrastructure.structured_call import (
    QUIRKS,
    ProviderQuirks,
    StructuredCall,
)
from drtc_chatbot.shared_kernel.domain import InvariantViolationError

__all__ = ["QUIRKS", "ChatCompletionsAnswerGenerator", "ProviderQuirks"]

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
        self._call = StructuredCall(
            provider,
            api_key,
            model,
            reasoning_effort=reasoning_effort,
            max_output_tokens=max_output_tokens,
            timeout_seconds=timeout_seconds,
            client=client,
            base_url=base_url,
        )
        self._sleep = sleep

    @property
    def provider(self) -> str:
        return self._call.provider

    @property
    def model(self) -> str:
        return self._call.model

    @property
    def data_notice(self) -> str | None:
        return self._call.quirks.data_notice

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
        parsed = await self._call.parse(
            system_prompt(), render_user_message(request.question, request.evidence), AnswerSchema
        )
        try:
            draft = parsed.value.to_draft()
        except InvariantViolationError:
            draft = None
        if draft is None:
            raise GenerationUnavailableError(GenerationFailure.INVALID_SCHEMA)
        return Generation(
            draft, parsed.tokens_in, parsed.tokens_out, parsed.usage_estimated, latency_ms=0.0
        )
