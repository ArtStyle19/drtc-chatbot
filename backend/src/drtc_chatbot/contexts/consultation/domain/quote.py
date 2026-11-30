"""Verbatim quotes: does a phrase the model says it copied really appear in the passage?

The server never trusts a quote: it normalises both texts the same way and looks for the phrase. What is
set aside is only typography (quotation marks, dashes, ordinal signs, spacing, hyphenation at the end of a line) and
case; ACCENTS ARE KEPT because they change the word (``año`` is not ``ano``). A phrase may use ``[...]``
(or ``…`` or ``...``) to join fragments, which must appear in order. A quote has to be long enough to prove
something: "de la" is in every article (constitution I.2, spec 005 FR-015/FR-016).
"""

import re
import unicodedata
from enum import StrEnum

MIN_QUOTE_WORDS = 6
MIN_FRAGMENT_WORDS = (
    3  # only when a quote is made of several fragments: "de la [...] el de" proves nothing
)

# Quotation marks are not words: they are dropped on both sides, so a model that wraps part of a phrase in
# quotes still matches the passage, which may or may not have them (straight, angle and curly ones).
_QUOTATION_MARKS = str.maketrans(
    dict.fromkeys("\"'`\u00ab\u00bb\u201a\u201c\u201d\u201e\u2018\u2019\u00b4", None)
)
_DASHES = str.maketrans(dict.fromkeys("‐‑‒–—―−", "-"))
_END_OF_LINE_HYPHEN = re.compile(r"(?<=\w)-[ \t]*\n\s*(?=\w)")
_SPACES = re.compile(r"[\s\u00a0\u2000-\u200b\u202f\u205f\u3000]+")
_ORDINAL_SIGN = re.compile(r"\bn\s*\.?\s*[°º]")  # N.° / Nº / N°
_NUMBER_ABBREVIATION = re.compile(r"\b(?:nro|n[úu]m)\s*\.\s*")  # Nro. / Núm. (after the casefold)
_FRAGMENT_SEPARATOR = re.compile(r"\[\s*(?:\.\.\.|…)\s*\]|…|\.\.\.")
_EDGE = " .,;:"
_WORD = re.compile(r"\w+")


class QuoteCheck(StrEnum):
    OK = "ok"
    TOO_SHORT = "too_short"
    NOT_FOUND = "not_found"


def normalize(text: str) -> str:
    """The form in which two texts are compared. Idempotent."""
    s = unicodedata.normalize("NFC", text).replace("­", "")
    s = _END_OF_LINE_HYPHEN.sub("", s)
    s = s.translate(_QUOTATION_MARKS).translate(_DASHES)
    s = s.casefold().replace("№", "n")
    s = _ORDINAL_SIGN.sub("n ", s)
    s = _NUMBER_ABBREVIATION.sub("n ", s)
    return _SPACES.sub(" ", s).strip()


def _words(fragment: str) -> int:
    return len(_WORD.findall(fragment))


def fragments(quote: str) -> list[str]:
    """The normalised pieces of a quote, split at ``[...]``; empty pieces and their edge punctuation dropped."""
    pieces = (normalize(piece).strip(_EDGE) for piece in _FRAGMENT_SEPARATOR.split(quote))
    return [piece for piece in pieces if piece]


def check_quote(quote: str, *, haystack: str) -> QuoteCheck:
    """``haystack`` is ALREADY normalised (a validator normalises each passage once)."""
    pieces = fragments(quote)
    total = sum(_words(piece) for piece in pieces)
    if total < MIN_QUOTE_WORDS or (
        len(pieces) > 1 and any(_words(piece) < MIN_FRAGMENT_WORDS for piece in pieces)
    ):
        return QuoteCheck.TOO_SHORT
    position = 0
    for piece in pieces:
        found = haystack.find(piece, position)
        if found < 0:
            return QuoteCheck.NOT_FOUND
        position = found + len(piece)
    return QuoteCheck.OK


def find_quote(quote: str, text: str) -> bool:
    return check_quote(quote, haystack=normalize(text)) is QuoteCheck.OK


def contains(needle: str, text: str) -> bool:
    """Whether ``needle`` is in ``text`` once both are normalised, WHATEVER its length.

    ``find_quote`` is the validator's rule for a model's quote (it demands 6 words so that a few common words do
    not pass as evidence). This one is for measuring: the supporting text a reviewer wrote may be short.
    """
    wanted = normalize(needle).strip(_EDGE)
    return bool(wanted) and wanted in normalize(text)
