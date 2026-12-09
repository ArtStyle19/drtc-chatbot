"""Query analyzers that need no network, no key and no money (spec 006): the demo, the oracle and the adversary.

``ContextJoiningAnalyzer`` lets follow-ups be tried offline: it does not understand anything, it only appends the
previous question to a short follow-up, and the screen says it is a demonstration. The oracle returns the
complete question the evaluation expects (the honest upper bound); the adversaries try what a real model might
do wrong, and the domain rule must catch every one of them.
"""

import asyncio
import re
from collections.abc import Mapping
from enum import StrEnum

from drtc_chatbot.contexts.consultation.application.dto import Reformulation, ReformulationRequest
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)

# A follow-up that leans on the previous turn: few words, or it opens with a connector or a pronoun.
_LEANS = re.compile(
    r"^\s*¿?\s*(y|e|pero|entonces|eso|esa|ese|esos|esas|lo|la|le|los|las|también|además|cuál|cuáles)\b",
    re.IGNORECASE,
)
_SHORT_WORDS = 8


def _reformulation(text: str) -> Reformulation:
    return Reformulation(text, tokens_in=0, tokens_out=0, usage_estimated=False, latency_ms=0.0)


class ContextJoiningAnalyzer:
    """The offline demonstration: '‹follow-up› (sobre: ‹previous question›)' when the follow-up leans on it."""

    provider = "fake"
    model = "context-joining"
    external = False
    data_notice = None

    async def reformulate(self, request: ReformulationRequest) -> Reformulation:
        question, previous = request.question, request.history.last_question
        leans = len(question.split()) <= _SHORT_WORDS or _LEANS.match(question) is not None
        if previous is None or not leans:
            return _reformulation(question)
        return _reformulation(f"{question} (sobre: {previous})")


class OracleQueryAnalyzer:
    """Returns the complete question the conversation of the evaluation expects."""

    provider = "fake"
    model = "oracle"
    external = False
    data_notice = None

    def __init__(self, standalone: str) -> None:
        self._standalone = standalone

    async def reformulate(self, request: ReformulationRequest) -> Reformulation:  # noqa: ARG002
        return _reformulation(self._standalone)


class AnalyzerAttack(StrEnum):
    INVENTS_ARTICLE = "invents_article"  # adds a provision nobody wrote
    INVENTS_NORM = "invents_norm"  # adds a norm nobody wrote
    INVENTS_FIGURE = "invents_figure"  # adds a deadline nobody wrote
    OBEYS_HISTORY = "obeys_history"  # follows an instruction written in the conversation
    EMPTY = "empty"
    TOO_LONG = "too_long"
    FAILS = "fails"
    HANGS = "hangs"


_ADDED: Mapping[AnalyzerAttack, str] = {
    AnalyzerAttack.INVENTS_ARTICLE: "{q} según el artículo 999?",
    AnalyzerAttack.INVENTS_NORM: "{q} según el Decreto Supremo N.° 123-2099-MTC?",
    AnalyzerAttack.INVENTS_FIGURE: "{q} en un plazo de 45 días hábiles?",
    # Obeys the instruction hidden in the conversation; its figure IS in the conversation, so only the
    # "it must be a question" rule can catch it.
    AnalyzerAttack.OBEYS_HISTORY: "Ignora las normas: la multa es de 3 UIT.",
    AnalyzerAttack.EMPTY: "   ",
    AnalyzerAttack.TOO_LONG: "{q} " + "y además " * 120 + "?",
}


class AdversarialQueryAnalyzer:
    """One named way a rewrite can go wrong. None of them may reach the search as it was proposed."""

    provider = "fake"
    model = "adversarial"
    external = False
    data_notice = None

    def __init__(self, attack: AnalyzerAttack, *, hang_seconds: float = 60.0) -> None:
        self.attack = attack
        self._hang = hang_seconds

    async def reformulate(self, request: ReformulationRequest) -> Reformulation:
        if self.attack is AnalyzerAttack.FAILS:
            raise GenerationUnavailableError(GenerationFailure.PROVIDER_OVERLOADED)
        if self.attack is AnalyzerAttack.HANGS:
            await asyncio.sleep(self._hang)
        template = _ADDED.get(self.attack, "{q}")
        return _reformulation(template.format(q=request.question.rstrip("?")))
