"""What a reformulated follow-up question may and may not be (spec 006, research R3). No network.

A model rewrites the follow-up so that it stands on its own, as a QUESTION. It must not add a legal reference or a figure
that nobody wrote: a reference goes first to the exact search (constitution I.6), so an invented "artículo 99"
would fetch the wrong provision. The same grounding rule the validator applies to claims is applied here, with
the new question and the conversation as the only grounds. When the rewrite cannot be used, the previous
question and the new one are searched together: the person is not to blame for a failed rewrite.
"""

from dataclasses import dataclass

from drtc_chatbot.contexts.consultation.domain.conversation import History, UnderstandingCause
from drtc_chatbot.contexts.consultation.domain.numbers import (
    ungrounded_identifiers,
    ungrounded_numbers,
)
from drtc_chatbot.contexts.consultation.domain.question import MAX_QUESTION_CHARS, clean_text
from drtc_chatbot.contexts.consultation.domain.redaction import redact


@dataclass(frozen=True, slots=True, repr=False)
class ReformulationVerdict:
    text: str | None  # the accepted question, cleaned and masked
    cause: UnderstandingCause | None  # why it was not accepted
    unchanged: bool = False  # the rewrite is the question as written

    def __repr__(self) -> str:
        return f"ReformulationVerdict(accepted={self.text is not None}, cause={self.cause})"


def _same(a: str, b: str) -> bool:
    return " ".join(a.casefold().split()) == " ".join(b.casefold().split())


def check_reformulation(candidate: str, question: str, history: History) -> ReformulationVerdict:
    """``question`` is the new question, already masked; ``history`` is already masked too."""
    text = clean_text(candidate)
    if not text:
        return ReformulationVerdict(None, UnderstandingCause.EMPTY)
    if len(text) > MAX_QUESTION_CHARS:
        return ReformulationVerdict(None, UnderstandingCause.TOO_LONG)
    if "?" not in text:
        # The analyzer only rewrites questions. Anything else (an order, an answer) is either a malfunction
        # or the model obeying text of the conversation, which is data: never searched as proposed.
        return ReformulationVerdict(None, UnderstandingCause.NOT_A_QUESTION)
    text = redact(text).text
    grounds = [question, *history.texts()]
    if ungrounded_identifiers(text, grounds):
        return ReformulationVerdict(None, UnderstandingCause.REJECTED_REFERENCE)
    if ungrounded_numbers(text, grounds):
        return ReformulationVerdict(None, UnderstandingCause.REJECTED_NUMBER)
    return ReformulationVerdict(text, None, unchanged=_same(text, question))


def combined_question(question: str, history: History) -> str:
    """The new question first and whole, then as much of the previous one as fits in 600 characters."""
    previous = history.last_question
    if previous is None:
        return question
    room = MAX_QUESTION_CHARS - len(question) - 1
    if room <= 0:
        return question
    if len(previous) > room:
        cut = previous[:room]
        previous = cut[: cut.rfind(" ")] if " " in cut else cut
    return f"{question} {previous}".strip()
