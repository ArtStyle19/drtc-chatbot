"""One call to a Chat Completions model with a STRICT JSON schema, for OpenAI and Gemini (its compatible endpoint).

Shared by the answer generator (spec 005) and the query analyzer (spec 006). Every failure becomes a
``GenerationUnavailableError`` with a FIXED message, raised OUTSIDE the ``except`` block: an SDK or validation error
may repeat the request (the question, the passages, the conversation) or the key, and the cause chain must not
carry them anywhere (constitution VI). Only the exception's class and numeric code are ever read.
"""

from dataclasses import dataclass
from typing import cast

import openai
import pydantic
from openai import AsyncOpenAI
from openai.types.chat import ParsedChatCompletion
from pydantic import BaseModel, SecretStr

from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.domain.pricing import estimate_tokens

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


@dataclass(frozen=True, slots=True, repr=False)
class Parsed[T: BaseModel]:
    value: T
    tokens_in: int
    tokens_out: int
    usage_estimated: bool

    def __repr__(self) -> str:  # the value may repeat what was asked
        return f"Parsed(tokens={self.tokens_in}+{self.tokens_out})"


class StructuredCall:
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
    ) -> None:
        quirks = QUIRKS[provider]
        self.provider = provider
        self.quirks = quirks
        self.model = model
        self._effort = reasoning_effort
        self._max_tokens = max_output_tokens
        self._client = client or AsyncOpenAI(
            api_key=api_key.get_secret_value(),
            base_url=base_url or quirks.base_url,
            timeout=timeout_seconds,
            max_retries=0,  # the callers decide whether a failure is worth one more try
        )

    async def parse[T: BaseModel](self, system: str, user: str, schema: type[T]) -> Parsed[T]:
        options: dict[str, object] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": schema,
            "max_completion_tokens": self._max_tokens,
            "reasoning_effort": self._effort,
        }
        if self.quirks.send_store:
            options["store"] = False
        failure: GenerationUnavailableError | None = None
        completion: ParsedChatCompletion[T] | None = None
        try:
            # The options travel as a dict (provider quirks), so the SDK cannot infer the parsed type.
            completion = cast(
                "ParsedChatCompletion[T]",
                await self._client.chat.completions.parse(**options),  # type: ignore[arg-type]
            )
        except GenerationUnavailableError:
            raise
        except Exception as error:  # noqa: BLE001 - every SDK failure becomes a fixed message
            failure = unavailable(error)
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

        usage = completion.usage
        if usage is not None:
            tokens_in, tokens_out, estimated = usage.prompt_tokens, usage.completion_tokens, False
        else:  # some providers do not report usage: an upper-bound estimate, flagged as such
            tokens_in = estimate_tokens(len(system) + len(user))
            tokens_out = estimate_tokens(len(message.content or ""))
            estimated = True
        return Parsed(parsed, tokens_in, tokens_out, estimated)


def unavailable(error: Exception) -> GenerationUnavailableError:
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
