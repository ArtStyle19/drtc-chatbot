"""Builds the pack of evidence the model reads from what the search found, inside a character budget.

A provision enters WHOLE or not at all: cutting a text could make a quote true of a different sentence. Order:
what the search matched first, then the heading of its unit, then the rest of the unit in document order. When
the budget runs out the provisions that do not fit are counted, not truncated (an annex of 35,000 characters
enters only through the passages that matched).
"""

from dataclasses import dataclass

from drtc_chatbot.contexts.consultation.application.dto import RetrievedEvidence, RetrievedNode
from drtc_chatbot.contexts.consultation.domain.evidence import EvidenceItem, EvidencePack

# Provisions the reader marks as unreliable and that must not reach the model (the text is not the current one).
EXCLUDED_WARNINGS = frozenset({"paragraph_replacement_unapplied"})


@dataclass(frozen=True, slots=True)
class _Candidate:
    unit_rank: int
    priority: int  # 0 matched, 1 the unit's own heading, 2 the rest
    order: int  # document order inside the unit
    node: RetrievedNode


class EvidencePackBuilder:
    def __init__(self, *, max_chars: int) -> None:
        self._max_chars = max_chars

    def build(self, evidence: RetrievedEvidence) -> EvidencePack:
        candidates = [
            _Candidate(rank, self._priority(node, unit.unit_path), order, node)
            for rank, unit in enumerate(evidence.units)
            for order, node in enumerate(unit.nodes)
            if node.text.strip() and not EXCLUDED_WARNINGS & set(node.review_warnings)
        ]
        chosen: list[_Candidate] = []
        used = omitted = 0
        # Budget goes by priority across ALL units (matches before context), the display order is by unit.
        for candidate in sorted(candidates, key=lambda c: (c.priority, c.unit_rank, c.order)):
            size = len(candidate.node.text)
            if used + size <= self._max_chars:
                chosen.append(candidate)
                used += size
            else:
                omitted += 1
        chosen.sort(key=lambda c: (c.unit_rank, c.priority, c.order))
        items = tuple(self._item(number, c.node) for number, c in enumerate(chosen, start=1))
        return EvidencePack.create(
            items,
            omitted_by_budget=omitted,
            best_similarity=evidence.best_similarity,
            embedding_model=evidence.embedding_model,
            retrieval_degraded=evidence.degraded,
        )

    @staticmethod
    def _priority(node: RetrievedNode, unit_path: str) -> int:
        if node.matched:
            return 0
        return 1 if node.path == unit_path else 2

    @staticmethod
    def _item(number: int, node: RetrievedNode) -> EvidenceItem:
        return EvidenceItem(
            id=f"E{number}",
            instrument_id=node.instrument_id,
            instrument_short_name=node.instrument_short_name,
            version_id=node.version_id,
            edition_label=node.edition_label,
            verification_status=node.verification_status,
            path=node.path,
            unit_path=node.unit_path,
            kind=node.kind,
            label=node.label,
            text=node.text,
            page_start=node.page_start,
            page_end=node.page_end,
            citation=node.citation,
            citation_formal=node.citation_formal,
            review_warnings=node.review_warnings,
            matched=node.matched,
        )
