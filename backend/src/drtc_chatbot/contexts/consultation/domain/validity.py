"""What the server says about validity: the model is not allowed to (constitution I.1).

The sentence and the evidence state are computed from the status of the editions the answer cites. An
edition that is not ``verified_current`` is never described as in force; the number shown is a COUNT of
provisions, never a "confidence" invented by the model.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from drtc_chatbot.contexts.consultation.domain.evidence import EvidenceItem, Verification

DISCLAIMER = "Herramienta orientativa: no constituye opinión legal oficial de la DRTC Puno."

_NONE_VERIFIED = "Las ediciones citadas no están verificadas frente a la fuente oficial: este texto no se presenta como vigente."
_ALL_VERIFIED = "Las ediciones citadas están verificadas como vigentes frente a la fuente oficial."
_SOME_VERIFIED = "Solo algunas de las ediciones citadas están verificadas como vigentes; el resto no se presenta como vigente."
_REPLACED = " Alguna de las ediciones citadas figura como sustituida o derogada."


def validity_statement(statuses: Iterable[Verification]) -> str:
    states = list(statuses)
    if not states:
        return ""
    verified = [state.may_be_presented_as_current for state in states]
    if all(verified):
        sentence = _ALL_VERIFIED
    elif any(verified):
        sentence = _SOME_VERIFIED
    else:
        sentence = _NONE_VERIFIED
    if any(state in {Verification.SUPERSEDED, Verification.REPEALED} for state in states):
        sentence += _REPLACED
    return sentence


@dataclass(frozen=True, slots=True)
class EvidenceState:
    cited: int
    verified_current: int
    unverified: int

    @property
    def label(self) -> str:
        provisions = "disposición citada" if self.cited == 1 else "disposiciones citadas"
        verified = (
            "verificada como vigente" if self.verified_current == 1 else "verificadas como vigentes"
        )
        return f"{self.cited} {provisions} · {self.verified_current} {verified}"


def evidence_state(items: Iterable[EvidenceItem]) -> EvidenceState:
    """Distinct provisions cited (one per edition and path), split by whether they are verified as current."""
    distinct = {(item.version_id, item.path): item for item in items}
    verified = sum(
        1 for item in distinct.values() if item.verification_status.may_be_presented_as_current
    )
    return EvidenceState(
        cited=len(distinct), verified_current=verified, unverified=len(distinct) - verified
    )
