"""Masks the personal identifiers a question may carry before they leave the server (constitution VI, Ley 29733).

Only STRUCTURED identifiers can be recognised reliably: DNI, RUC, phones, e-mails and vehicle plates. Names
cannot, so the screen warns about them. Legal identifiers (Ley 27181, DS 017-2009-MTC, art. 218.2, "30 días",
"0,5 UIT") must come out untouched or the question would lose its meaning: every pattern refuses to match
inside a longer number or next to a dot, comma or hyphen that makes it part of one.

When in doubt the choice is to mask: a harmless number hidden costs a worse search, a DNI leaked costs a breach.
"""

import re
from dataclasses import dataclass
from enum import StrEnum


class RedactionKind(StrEnum):
    DNI = "dni"
    RUC = "ruc"
    PHONE = "phone"
    EMAIL = "email"
    PLATE = "plate"


_TOKENS = {
    RedactionKind.DNI: "[DNI]",
    RedactionKind.RUC: "[RUC]",
    RedactionKind.PHONE: "[TELÉFONO]",
    RedactionKind.EMAIL: "[CORREO]",
    RedactionKind.PLATE: "[PLACA]",
}

_START = r"(?<![\w.,\-])"  # not in the middle of a word, a decimal, a hyphenated code or a thousands number
_END = r"(?![\w]|[.,]\d)"
_PATTERNS: tuple[tuple[RedactionKind, re.Pattern[str]], ...] = (
    (RedactionKind.EMAIL, re.compile(r"(?<![\w.+\-])[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")),
    (RedactionKind.RUC, re.compile(rf"{_START}(?:10|15|16|17|20)\d{{9}}{_END}")),
    (
        RedactionKind.PHONE,
        re.compile(rf"{_START}(?:\+?51[ \-]?)?9\d{{2}}[ \-]?\d{{3}}[ \-]?\d{{3}}{_END}"),
    ),
    (RedactionKind.PHONE, re.compile(rf"{_START}\(?0\d{{1,2}}\)?[ \-]?\d{{6,7}}{_END}")),
    (RedactionKind.DNI, re.compile(rf"{_START}\d{{8}}{_END}")),
    (
        RedactionKind.PLATE,
        re.compile(r"(?<![\w\-])([A-Za-z]{3}-?\d{3}|[A-Za-z]\d[A-Za-z]-?\d{3})(?![\w\-])"),
    ),
)
# Three letters and three digits that are NOT a plate: acronyms and abbreviations of the legal domain.
_NOT_PLATES = frozenset(
    {
        "UIT",
        "DNI",
        "RUC",
        "MTC",
        "SAT",
        "SBS",
        "MEF",
        "PCM",
        "JUS",
        "ITV",
        "CAT",
        "ART",
        "INC",
        "LIT",
        "NUM",
        "NRO",
        "PAG",
        "LEY",
        "DEC",
        "RES",
        "ORD",
        "CAP",
        "TIT",
        "SEC",
        "ANX",
        "DRT",
    }
)


@dataclass(frozen=True, slots=True)
class Redaction:
    kind: RedactionKind
    count: int


@dataclass(frozen=True, slots=True, repr=False)
class Redacted:
    text: str
    redactions: tuple[Redaction, ...]

    def __repr__(self) -> str:  # never print the text: it is what a person asked
        return f"Redacted(chars={len(self.text)}, redactions={self.redactions!r})"


def redact(text: str) -> Redacted:
    counts: dict[RedactionKind, int] = {}
    for kind, pattern in _PATTERNS:

        def mask(match: re.Match[str], kind: RedactionKind = kind) -> str:
            if kind is RedactionKind.PLATE and match.group(1)[:3].upper() in _NOT_PLATES:
                return match.group(0)
            counts[kind] = counts.get(kind, 0) + 1
            return _TOKENS[kind]

        text = pattern.sub(mask, text)
    return Redacted(text, tuple(Redaction(kind, count) for kind, count in counts.items()))
