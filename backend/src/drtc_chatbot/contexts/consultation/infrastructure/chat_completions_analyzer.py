"""QueryAnalyzer over Chat Completions (spec 006): OpenAI and Gemini, the same adapter as the answers.

It only proposes a complete question; the domain decides whether it can be used (``check_reformulation``). There is
NO retry: a follow-up that cannot be rewritten in time is searched together with the previous question, which is
better than making the person wait twice.
"""

import time

from openai import AsyncOpenAI
from pydantic import SecretStr

from drtc_chatbot.contexts.consultation.application.dto import Reformulation, ReformulationRequest
from drtc_chatbot.contexts.consultation.infrastructure.prompt import (
    reformulation_prompt,
    render_reformulation_message,
)
from drtc_chatbot.contexts.consultation.infrastructure.reformulation_schema import (
    ReformulationSchema,
)
from drtc_chatbot.contexts.consultation.infrastructure.structured_call import StructuredCall


class ChatCompletionsQueryAnalyzer:
    external = True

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

    @property
    def provider(self) -> str:
        return self._call.provider

    @property
    def model(self) -> str:
        return self._call.model

    @property
    def data_notice(self) -> str | None:
        return self._call.quirks.data_notice

    async def reformulate(self, request: ReformulationRequest) -> Reformulation:
        started = time.perf_counter()
        parsed = await self._call.parse(
            reformulation_prompt(),
            render_reformulation_message(request.question, request.history),
            ReformulationSchema,
        )
        return Reformulation(
            parsed.value.standalone_question,
            parsed.tokens_in,
            parsed.tokens_out,
            parsed.usage_estimated,
            latency_ms=round((time.perf_counter() - started) * 1000, 1),
        )
