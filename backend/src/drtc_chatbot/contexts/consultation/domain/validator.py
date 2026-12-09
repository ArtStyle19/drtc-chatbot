"""The citation validator: the rule that makes the assistant trustworthy (constitution I.2).

It receives what the model PROPOSED (a draft) and the evidence THE SERVER gave it, and returns only what it can
back up. Everything is deterministic and pure; nothing here calls a model.

For each claim, in this order, the first failure drops it:
  1. it cites at least one passage, and every id it cites exists in the pack;
  2. every quote it brings is a normalised substring of THE PASSAGE IT CITES and long enough (a quote that
     is present but wrong drops the claim: a made-up quote is a sign the model cannot be trusted there);
     a RULE needs at least one quote;
  3. its figures and the legal identifiers it mentions appear in the passages it cites;
  4. it does not say that a norm is in force or repealed, unless a cited edition is verified as current.

Then, by section: a failed or missing CONCLUSION, or a LEGAL BASIS left empty, means no answer (abstention);
other dropped claims give a partial answer that says how many were left out.

The check on step 4 is a safety net, not the control: the schema and the prompt forbid talking about validity,
and the sentence the person reads is written by the server (``validity.py``).
"""

import re
import unicodedata
from dataclasses import dataclass

from drtc_chatbot.contexts.consultation.domain.answer import (
    AbstentionReason,
    Claim,
    ClaimKind,
    DraftAnswer,
    DroppedClaim,
    DropReason,
    Outcome,
    Section,
    ValidatedAnswer,
    ValidatedCitation,
    ValidatedClaim,
)
from drtc_chatbot.contexts.consultation.domain.evidence import EvidenceItem, EvidencePack
from drtc_chatbot.contexts.consultation.domain.numbers import (
    ungrounded_identifiers,
    ungrounded_numbers,
)
from drtc_chatbot.contexts.consultation.domain.quote import QuoteCheck, check_quote, normalize
from drtc_chatbot.contexts.consultation.domain.validity import (
    DISCLAIMER,
    evidence_state,
    validity_statement,
)

# Statements ABOUT THE NORM being in force (not any use of the word: "autorización vigente", "plazo de vigencia"
# and "se rige por" are ordinary). Compared without accents and in lower case.
_VALIDITY_PATTERNS = (
    r"\ben vigor\b",
    r"\bderogad[oa]s?\b",
    r"\bya no (?:rige|aplica|esta vigente|se aplica)\b",
    r"\bdejo de (?:regir|estar vigente|aplicarse)\b",
    r"\b(?:esta|estan|sigue|siguen|permanece|permanecen|continua|continuan|se encuentra|se encuentran|es|son)\s+"
    r"(?:(?:actualmente|aun|todavia|plenamente)\s+)*vigentes?\b",
    r"\bactualmente vigentes?\b",
    r"\b(?:texto|norma|ley|reglamento|disposicion|articulo|version|edicion|numeral)\s+vigentes?\b",
)
_VALIDITY = re.compile("|".join(_VALIDITY_PATTERNS))


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def states_validity(text: str) -> bool:
    return bool(_VALIDITY.search(_plain(text)))


@dataclass(frozen=True, slots=True)
class Validation:
    answer: ValidatedAnswer | None
    abstention_reason: AbstentionReason | None
    dropped: tuple[DroppedClaim, ...]
    claims_validated: int


class CitationValidator:
    def validate(self, draft: DraftAnswer, pack: EvidencePack) -> Validation:
        if draft.outcome is Outcome.OUT_OF_SCOPE:
            return Validation(None, AbstentionReason.OUT_OF_SCOPE, (), 0)
        if draft.outcome is Outcome.INSUFFICIENT_EVIDENCE:
            return Validation(None, AbstentionReason.INSUFFICIENT_EVIDENCE, (), 0)

        haystacks = {item.id: normalize(item.text) for item in pack.items}
        sections: dict[Section, tuple[ValidatedClaim, ...]] = {}
        dropped: list[DroppedClaim] = []
        for section in Section:
            kept: list[ValidatedClaim] = []
            for claim in draft.claims(section):
                result = self._claim(claim, pack, haystacks)
                if isinstance(result, DropReason):
                    dropped.append(DroppedClaim(section, result))
                else:
                    kept.append(result)
            if kept:
                sections[section] = tuple(kept)
        validated = sum(len(claims) for claims in sections.values())

        if not draft.conclusion:
            return Validation(
                None, AbstentionReason.INSUFFICIENT_EVIDENCE, tuple(dropped), validated
            )
        conclusion_failed = any(d.section is Section.CONCLUSION for d in dropped)
        if conclusion_failed or Section.LEGAL_BASIS not in sections:
            return Validation(None, AbstentionReason.UNSUPPORTED_CLAIMS, tuple(dropped), validated)

        cited = self._cited_items(sections, pack)
        answer = ValidatedAnswer(
            sections=sections,
            omitted_claims=len(dropped),
            validity_statement=validity_statement(item.verification_status for item in cited),
            evidence_state=evidence_state(cited),
            disclaimer=DISCLAIMER,
            dropped=tuple(dropped),
        )
        return Validation(answer, None, tuple(dropped), validated)

    @staticmethod
    def _cited_items(
        sections: dict[Section, tuple[ValidatedClaim, ...]], pack: EvidencePack
    ) -> list[EvidenceItem]:
        ids = {
            citation.evidence_id
            for claims in sections.values()
            for claim in claims
            for citation in claim.citations
        }
        return [item for item in pack.items if item.id in ids]

    @staticmethod
    def _claim(
        claim: Claim, pack: EvidencePack, haystacks: dict[str, str]
    ) -> ValidatedClaim | DropReason:
        if not claim.citations:
            return DropReason.NO_CITATION
        items: list[EvidenceItem] = []
        for citation in claim.citations:
            item = pack.get(citation.evidence_id)
            if item is None:
                return DropReason.UNKNOWN_EVIDENCE_ID
            items.append(item)

        validated: list[ValidatedCitation] = []
        has_quote = False
        for citation, item in zip(claim.citations, items, strict=True):
            quote = (citation.quote or "").strip() or None
            if quote is not None:
                check = check_quote(quote, haystack=haystacks[item.id])
                if check is QuoteCheck.TOO_SHORT:
                    return DropReason.QUOTE_TOO_SHORT
                if check is QuoteCheck.NOT_FOUND:
                    return DropReason.QUOTE_NOT_FOUND
                has_quote = True
            validated.append(ValidatedCitation(item.id, quote))
        if claim.kind is ClaimKind.RULE and not has_quote:
            return DropReason.QUOTE_MISSING

        grounding = [
            text
            for item in items
            for text in (item.text, item.citation, item.instrument_short_name)
        ]
        if ungrounded_numbers(claim.text, grounding):
            return DropReason.NUMBER_NOT_GROUNDED
        if ungrounded_identifiers(claim.text, grounding):
            return DropReason.REFERENCE_NOT_GROUNDED
        if states_validity(claim.text) and not any(
            item.verification_status.may_be_presented_as_current for item in items
        ):
            return DropReason.VALIDITY_CLAIM
        return ValidatedClaim(claim.text, claim.kind, tuple(validated))
