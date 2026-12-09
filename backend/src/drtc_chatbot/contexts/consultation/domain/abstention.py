"""When the assistant does not answer, and why: five causes, each with its own words (constitution I.7).

Gate 1 runs BEFORE spending anything on the model: no evidence, a degraded meaning search or, once calibrated, a
similarity too low for the embedding model that produced it. The similarity threshold belongs to one model
(cosines of different models live on different scales) and ships in observation mode: it records that it
WOULD have cut and cuts nothing until it is calibrated with data (research R7). Gates 2 and 3 (the model says
it cannot; the claims do not survive validation) are decided from the model's outcome and the validator.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from drtc_chatbot.contexts.consultation.domain.answer import Abstention, AbstentionReason
from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack

VECTOR_DEGRADED_CODES = frozenset({"vector_unavailable", "vector_not_indexed"})

ABSTENTION_MESSAGES: Mapping[AbstentionReason, str] = {
    AbstentionReason.OUT_OF_SCOPE: (
        "Las tres normas cargadas (Ley 27181, RENAT y TUO de la Ley 27444) no tratan este tema. "
        "Puede buscar por referencia o reformular la pregunta."
    ),
    AbstentionReason.INSUFFICIENT_EVIDENCE: (
        "No se encontraron en las normas cargadas disposiciones que respalden una respuesta a esta pregunta. "
        "Pruebe con otras palabras o busque por referencia."
    ),
    AbstentionReason.UNSUPPORTED_CLAIMS: (
        "No se pudieron comprobar contra el texto de las normas las afirmaciones de la respuesta, así que no se "
        "muestra. Puede revisar las disposiciones relacionadas en «Buscar en el texto»."
    ),
    AbstentionReason.SEARCH_DEGRADED: (
        "La búsqueda por significado no está disponible en este momento, así que no se puede preparar una "
        "respuesta confiable. Se muestran las disposiciones halladas por palabras como referencia."
    ),
    AbstentionReason.PROVIDER_FAILED: (
        "El servicio que redacta las respuestas no está disponible ahora. Se muestran las disposiciones "
        "relacionadas; puede reintentar en unos minutos."
    ),
}


def abstain(reason: AbstentionReason, *, missing_information: str | None = None) -> Abstention:
    return Abstention(reason, ABSTENTION_MESSAGES[reason], missing_information)


@dataclass(frozen=True, slots=True)
class GateDecision:
    abstention: Abstention | None
    observed_below_threshold: bool = (
        False  # the similarity was under the threshold (it cut only if enforced)
    )


class AbstentionPolicy:
    def __init__(
        self, *, min_similarity_by_model: Mapping[str, float] | None = None, enforce: bool = False
    ) -> None:
        self._thresholds = dict(min_similarity_by_model or {})
        self._enforce = enforce

    def before_drafting(self, pack: EvidencePack) -> GateDecision:
        if VECTOR_DEGRADED_CODES & set(pack.retrieval_degraded):
            return GateDecision(abstain(AbstentionReason.SEARCH_DEGRADED))
        if not pack.items:
            return GateDecision(abstain(AbstentionReason.INSUFFICIENT_EVIDENCE))
        threshold = self._thresholds.get(pack.embedding_model or "")
        below = (
            threshold is not None
            and pack.best_similarity is not None
            and pack.best_similarity < threshold
        )
        if below and self._enforce:
            return GateDecision(
                abstain(AbstentionReason.INSUFFICIENT_EVIDENCE), observed_below_threshold=True
            )
        return GateDecision(None, observed_below_threshold=below)
