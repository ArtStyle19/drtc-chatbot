"""Public facade of the ``retrieval`` context.

This is the ONLY module other bounded contexts may import (enforced by import-linter).
Expose use cases and plain-data DTOs here, never domain services or infrastructure.
"""

from collections.abc import Sequence
from pathlib import Path

from drtc_chatbot.contexts.retrieval.application.dto import (
    LookupHit,
    LookupResult,
    LookupStatus,
    MatchedPassage,
    SearchFacet,
    SearchMode,
    SearchResponse,
    SearchResult,
)
from drtc_chatbot.contexts.retrieval.application.lookup_reference import LookupReference
from drtc_chatbot.contexts.retrieval.application.ports import Segment
from drtc_chatbot.contexts.retrieval.application.search_passages import SearchPassages
from drtc_chatbot.contexts.retrieval.domain.evaluation import GoldenCitation, GoldenQuestion
from drtc_chatbot.contexts.retrieval.infrastructure.jsonl_golden_set import JsonlGoldenSet


def load_golden_questions(path: Path) -> Sequence[GoldenQuestion]:
    """The reviewed questions of a golden-set file (``evaluation/datasets/*.jsonl``)."""
    return JsonlGoldenSet(path).load()


__all__ = [
    "GoldenCitation",
    "GoldenQuestion",
    "LookupHit",
    "LookupReference",
    "LookupResult",
    "LookupStatus",
    "MatchedPassage",
    "SearchFacet",
    "SearchMode",
    "SearchPassages",
    "SearchResponse",
    "SearchResult",
    "Segment",
    "load_golden_questions",
]
