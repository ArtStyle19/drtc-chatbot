"""The question a person asks: cleaned, limited to 600 characters and masked. It never prints itself."""

import re
import unicodedata
from dataclasses import dataclass

from drtc_chatbot.contexts.consultation.domain.errors import QuestionInvalidError, QuestionProblem
from drtc_chatbot.contexts.consultation.domain.redaction import Redaction, redact

MAX_QUESTION_CHARS = 600
_REFUSE_WITHOUT_PROCESSING = (
    MAX_QUESTION_CHARS * 10
)  # anything this long is refused before spending time on it
_SPACES = re.compile(r"\s+")


def clean_text(raw: str) -> str:
    """NFC, no control or invisible characters (a paste may bring them), one space between words."""
    text = unicodedata.normalize("NFC", raw)
    text = "".join(
        " " if char in "\t\n\r " else char
        for char in text
        if unicodedata.category(char) not in {"Cc", "Cf"} or char in "\t\n\r"
    )
    return _SPACES.sub(" ", text).strip()


@dataclass(frozen=True, slots=True, repr=False)
class Question:
    text: str  # cleaned; may carry personal data: it is NEVER logged or sent anywhere
    redacted: str  # what retrieval and the provider receive
    redactions: tuple[Redaction, ...]

    @classmethod
    def create(cls, raw: str) -> Question:
        if len(raw) > _REFUSE_WITHOUT_PROCESSING:
            raise QuestionInvalidError(QuestionProblem.TOO_LONG)
        text = clean_text(raw)
        if not text:
            raise QuestionInvalidError(QuestionProblem.EMPTY)
        if len(text) > MAX_QUESTION_CHARS:
            raise QuestionInvalidError(QuestionProblem.TOO_LONG)
        masked = redact(text)
        return cls(text=text, redacted=masked.text, redactions=masked.redactions)

    def __repr__(self) -> str:
        return f"Question(chars={len(self.text)}, redactions={self.redactions!r})"
