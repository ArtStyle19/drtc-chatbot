"""The conversation a browser keeps and sends with a follow-up question (spec 006).

It lives ONLY in the browser (research R1): the server receives at most 3 earlier turns with every follow-up,
cleans them, masks them again (the browser is not trusted to have done it) and treats them as data. A prior
turn never backs an answer: it only helps to understand what the new question refers to. Nothing here prints
its text.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from drtc_chatbot.contexts.consultation.domain.errors import HistoryInvalidError, HistoryProblem
from drtc_chatbot.contexts.consultation.domain.question import MAX_QUESTION_CHARS, clean_text
from drtc_chatbot.contexts.consultation.domain.redaction import Redaction, RedactionKind, redact

MAX_PRIOR_TURNS = 3
MAX_CONCLUSION_CHARS = 1_200
_REFUSE_WITHOUT_PROCESSING = MAX_CONCLUSION_CHARS * 10


@dataclass(frozen=True, slots=True, repr=False)
class PriorTurn:
    question: str  # the complete question that turn was answered with, cleaned and masked
    conclusion: str | None  # the validated conclusion of that turn (None: it was an abstention)
    redactions: tuple[
        Redaction, ...
    ]  # what had to be masked AGAIN (the browser should have sent none)

    @classmethod
    def create(cls, question: str, conclusion: str | None) -> PriorTurn:
        if len(question) > _REFUSE_WITHOUT_PROCESSING:
            raise HistoryInvalidError(HistoryProblem.QUESTION_TOO_LONG)
        if conclusion is not None and len(conclusion) > _REFUSE_WITHOUT_PROCESSING:
            raise HistoryInvalidError(HistoryProblem.CONCLUSION_TOO_LONG)
        text = clean_text(question)
        if not text:
            raise HistoryInvalidError(HistoryProblem.QUESTION_EMPTY)
        if len(text) > MAX_QUESTION_CHARS:
            raise HistoryInvalidError(HistoryProblem.QUESTION_TOO_LONG)
        said = clean_text(conclusion) if conclusion is not None else ""
        if len(said) > MAX_CONCLUSION_CHARS:
            raise HistoryInvalidError(HistoryProblem.CONCLUSION_TOO_LONG)
        masked_question = redact(text)
        masked_conclusion = redact(said) if said else None
        counts: Counter[RedactionKind] = Counter()
        for masked in (masked_question, masked_conclusion):
            for item in masked.redactions if masked else ():
                counts[item.kind] += item.count
        return cls(
            question=masked_question.text,
            conclusion=masked_conclusion.text if masked_conclusion else None,
            redactions=tuple(Redaction(kind, count) for kind, count in counts.items()),
        )

    def __repr__(self) -> str:
        return f"PriorTurn(chars={len(self.question)}, conclusion={self.conclusion is not None})"


@dataclass(frozen=True, slots=True, repr=False)
class History:
    turns: tuple[PriorTurn, ...] = ()

    @classmethod
    def create(cls, raw: Sequence[tuple[str, str | None]]) -> History:
        """``raw``: (question, conclusion) of each earlier turn, oldest first."""
        if len(raw) > MAX_PRIOR_TURNS:
            raise HistoryInvalidError(HistoryProblem.TOO_MANY_TURNS)
        return cls(tuple(PriorTurn.create(question, conclusion) for question, conclusion in raw))

    @property
    def empty(self) -> bool:
        return not self.turns

    @property
    def last_question(self) -> str | None:
        return self.turns[-1].question if self.turns else None

    def texts(self) -> list[str]:
        """Everything the conversation said: what a reformulation may take its references and figures from."""
        return [
            text
            for turn in self.turns
            for text in (turn.question, turn.conclusion)
            if text is not None
        ]

    @property
    def redactions(self) -> tuple[Redaction, ...]:
        counts: Counter[RedactionKind] = Counter()
        for turn in self.turns:
            for item in turn.redactions:
                counts[item.kind] += item.count
        return tuple(Redaction(kind, count) for kind, count in counts.items())

    def __repr__(self) -> str:
        return f"History(turns={len(self.turns)})"


class UnderstandingMode(StrEnum):
    """How the question that was searched and answered came to be."""

    ORIGINAL = (
        "original"  # as the person wrote it (no conversation, or it already stood on its own)
    )
    REFORMULATED = "reformulated"  # rewritten to stand on its own, and accepted
    CORRECTED = "corrected"  # the person corrected the reformulation: it is used as written
    COMBINED = "combined"  # the reformulation could not be used: the previous question and the new one, together


class UnderstandingCause(StrEnum):
    """Why a follow-up was searched as COMBINED instead of reformulated."""

    REJECTED_REFERENCE = "rejected_reference"  # it named a provision or norm nobody wrote
    REJECTED_NUMBER = "rejected_number"  # it stated a figure nobody wrote
    NOT_A_QUESTION = (
        "not_a_question"  # an order or an answer instead of a question (it may obey the data)
    )
    EMPTY = "empty"
    TOO_LONG = "too_long"
    FAILED = "failed"  # the provider failed
    TIMEOUT = "timeout"
    NOT_CONFIGURED = "not_configured"  # there is no analyzer (provider "none")


@dataclass(frozen=True, slots=True, repr=False)
class Understanding:
    asked: str  # what the person wrote, masked (the only form of it the browser keeps)
    used: str  # what is searched and sent to the writer, masked
    mode: UnderstandingMode
    follow_up: bool  # there was an earlier conversation
    cause: UnderstandingCause | None = None

    @property
    def shown(self) -> bool:
        """The screen says how it understood the question when it is not what the person wrote."""
        return self.mode in {UnderstandingMode.REFORMULATED, UnderstandingMode.COMBINED}

    def __repr__(self) -> str:
        return (
            f"Understanding(mode={self.mode.value}, cause={self.cause}, follow_up={self.follow_up})"
        )
