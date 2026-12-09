"""How a follow-up question is understood (spec 006): rewritten by a QueryAnalyzer and checked by the domain.

Shared by the consultation and by the evaluation of follow-ups, so that what is measured is what runs. It never
raises for the provider: a failed, slow or unusable rewrite becomes the two questions searched together.
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

from drtc_chatbot.contexts.consultation.application.dto import Reformulation, ReformulationRequest
from drtc_chatbot.contexts.consultation.application.ports import QueryAnalyzer
from drtc_chatbot.contexts.consultation.domain.conversation import (
    History,
    Understanding,
    UnderstandingCause,
    UnderstandingMode,
)
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.domain.reformulation import (
    check_reformulation,
    combined_question,
)

REFORMULATION_PROMPT_VERSION = "reformulate.v1"


@dataclass(frozen=True, slots=True)
class FollowUpUnderstood:
    understanding: Understanding
    proposal: Reformulation | None  # what the analyzer proposed (for its cost), None if it failed
    failure: GenerationFailure | None
    latency_ms: float


async def understand_follow_up(
    question: str,
    history: History,
    analyzer: QueryAnalyzer | None,
    *,
    timeout_seconds: float,
    timer: Callable[[], float] = time.perf_counter,
) -> FollowUpUnderstood:
    """``question`` and ``history`` are already masked; ``history`` is not empty."""

    def combined(cause: UnderstandingCause) -> Understanding:
        return Understanding(
            question,
            combined_question(question, history),
            UnderstandingMode.COMBINED,
            follow_up=True,
            cause=cause,
        )

    if analyzer is None:
        return FollowUpUnderstood(combined(UnderstandingCause.NOT_CONFIGURED), None, None, 0.0)
    started = timer()
    failure: GenerationFailure | None = None
    proposal: Reformulation | None = None
    try:
        async with asyncio.timeout(timeout_seconds):
            proposal = await analyzer.reformulate(
                ReformulationRequest(question, history, REFORMULATION_PROMPT_VERSION)
            )
    except GenerationUnavailableError as error:
        failure = error.failure
    except TimeoutError:
        failure = GenerationFailure.TIMEOUT
    latency = round((timer() - started) * 1000, 1)
    if failure is not None or proposal is None:
        cause = (
            UnderstandingCause.TIMEOUT
            if failure is GenerationFailure.TIMEOUT
            else UnderstandingCause.FAILED
        )
        return FollowUpUnderstood(combined(cause), None, failure, latency)
    verdict = check_reformulation(proposal.text, question, history)
    if verdict.text is None:
        assert verdict.cause is not None  # noqa: S101 - a refused rewrite always says why
        return FollowUpUnderstood(combined(verdict.cause), proposal, None, latency)
    if verdict.unchanged:
        understood = Understanding(question, question, UnderstandingMode.ORIGINAL, follow_up=True)
    else:
        understood = Understanding(
            question, verdict.text, UnderstandingMode.REFORMULATED, follow_up=True
        )
    return FollowUpUnderstood(understood, proposal, None, latency)
