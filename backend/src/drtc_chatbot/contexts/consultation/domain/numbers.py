"""Numeric grounding: a paraphrase cannot change a figure of the norm.

Every figure a claim states (a deadline, a percentage, a fine in UIT, a year) must appear in a passage the
claim cites; so must every legal identifier it mentions ("artículo 99"), or the model could invent an article.
Numbers that are part of an identifier ("Ley 27181", "D.S. N.° 017-2009-MTC", "art. 5", "numeral 24.1") are
not figures: they are looked up as identifiers instead.

Limit, stated in the spec: only figures written WITH digits are checked ("quince (15)" gives 15; "un año"
gives nothing). The verbatim quote shown next to the paraphrase is the control for the rest.
"""

import re

_NAME = (
    r"leyes|ley|d\.?\s?s\.?|decretos?\s+(?:supremos?|legislativos?|de\s+urgencia)|d\.?\s?leg\.?|d\.?\s?u\.?"
    r"|resoluci[oó]n(?:es)?(?:\s+(?:directoral(?:es)?|ministerial(?:es)?|suprema|gerencial|subgerencial|regional"
    r"|ejecutiva|jefatural|presidencial|legislativa|administrativa|de\s+(?:gerencia|superintendencia|alcald[ií]a)))?"
    r"|ordenanzas?(?:\s+regional(?:es)?)?|art[ií]culos?|arts?\.?|numeral(?:es)?|incisos?|literal(?:es)?|anexos?"
    r"|cap[ií]tulos?|t[ií]tulos?|secci[oó]n|disposici[oó]n(?:es)?|p[áa]ginas?|pp?\."
)
_CODE = (
    r"\d[\w.\-/]*\w|\d"  # 27181, 017-2009-MTC, 218.2, 123-2020-MTC/15 (not a trailing full stop)
)
_IDENTIFIER = re.compile(
    rf"\b(?:{_NAME})\s*(?:n\s*\.?\s*[°º]\s*)?(?P<first>{_CODE})(?P<more>(?:\s*(?:,|y|e|o|u|al)\s*(?:{_CODE}))*)",
    re.IGNORECASE,
)
_CODE_TOKEN = re.compile(_CODE)
_NUMBER = re.compile(r"(?<![\w])\d+(?:[.,]\d+)*")
_THOUSANDS = re.compile(r"^\d{1,3}(?:[.,]\d{3})+$")


def identifiers_in(text: str) -> list[str]:
    """The numbers of the legal identifiers a text mentions, in order (``["99", "27181"]``)."""
    found: list[str] = []
    for match in _IDENTIFIER.finditer(text):
        found.append(match.group("first"))
        found.extend(_CODE_TOKEN.findall(match.group("more") or ""))
    return found


def numbers_in(text: str) -> list[str]:
    """The figures a text states with digits, leaving out the numbers that belong to legal identifiers."""
    without_identifiers = _IDENTIFIER.sub(" ", text)
    return _NUMBER.findall(without_identifiers)


def number_forms(token: str) -> frozenset[str]:
    """The ways a figure may be written: ``0,5`` = ``0.5``; ``1.000`` and ``1,000`` are one thousand."""
    if _THOUSANDS.match(token):
        return frozenset({re.sub(r"[.,]", "", token), token.replace(",", ".")})
    return frozenset({token.replace(",", ".")})


def _grounded_forms(texts: list[str]) -> frozenset[str]:
    forms: set[str] = set()
    for text in texts:
        for token in _NUMBER.findall(text):
            forms |= number_forms(token)
    return frozenset(forms)


def _mentions(identifier: str, texts: list[str]) -> bool:
    pattern = re.compile(rf"(?<![\w.,\-]){re.escape(identifier.casefold())}(?![\w]|[.,]\d)")
    return any(pattern.search(text.casefold()) for text in texts)


def ungrounded_numbers(claim_text: str, grounding_texts: list[str]) -> list[str]:
    """Figures of the claim that appear in none of ``grounding_texts``."""
    forms = _grounded_forms(grounding_texts)
    return [token for token in numbers_in(claim_text) if not (number_forms(token) & forms)]


def ungrounded_identifiers(claim_text: str, grounding_texts: list[str]) -> list[str]:
    """Legal identifiers the claim mentions ("artículo 99") that appear in none of ``grounding_texts``."""
    return [
        identifier
        for identifier in identifiers_in(claim_text)
        if not _mentions(identifier, grounding_texts)
    ]


def ungrounded(claim_text: str, grounding_texts: list[str]) -> list[str]:
    """Both kinds together (empty = everything the claim states with numbers is in the passages)."""
    return ungrounded_numbers(claim_text, grounding_texts) + ungrounded_identifiers(
        claim_text, grounding_texts
    )
