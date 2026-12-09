"""The evidence the model reads: passages of the norms with identifiers THE SERVER assigns (constitution I.2).

The model never writes a citation: it can only point to ``E1``…``En``, and the citation the person sees is the
one the server wrote for that passage. A pack is immutable and has a fingerprint (the hash of what the model
reads), so a consultation can be reproduced and audited without storing its text.
"""

import hashlib
import re
from dataclasses import dataclass
from enum import StrEnum

from drtc_chatbot.shared_kernel.domain import InvariantViolationError

_ID = re.compile(r"^E[1-9]\d*$")


class Verification(StrEnum):
    """How much is known about whether the edition's text is in force (mirrors the corpus' states)."""

    VERIFIED_CURRENT = "verified_current"
    UNVERIFIED = "unverified"
    PENDING_REVIEW = "pending_review"
    SUPERSEDED = "superseded"
    REPEALED = "repealed"
    UNKNOWN = "unknown"

    @property
    def may_be_presented_as_current(self) -> bool:
        return self is Verification.VERIFIED_CURRENT

    @classmethod
    def parse(cls, value: str) -> Verification:
        """A status another context sends; anything unrecognised is ``unknown``, never something stronger."""
        try:
            return cls(value)
        except ValueError:
            return cls.UNKNOWN


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    id: str
    instrument_id: str
    instrument_short_name: str
    version_id: str
    edition_label: str
    verification_status: Verification
    path: str
    unit_path: str
    kind: str
    label: str
    text: str  # the CURRENT text of the provision: never a replaced one
    page_start: int
    page_end: int
    citation: str  # written by the server (short citation of the provision)
    citation_formal: str  # written by the server: adds the edition and its verification status
    review_warnings: tuple[str, ...] = ()
    matched: bool = True  # found by the search (False: it came in as context of one that was)

    def __post_init__(self) -> None:
        if not _ID.match(self.id):
            raise InvariantViolationError("An evidence id is E1, E2, ...")
        if not self.text.strip():
            raise InvariantViolationError("An evidence item needs text")


@dataclass(frozen=True, slots=True)
class EvidencePack:
    items: tuple[EvidenceItem, ...]
    content_hash: str
    omitted_by_budget: int = 0
    best_similarity: float | None = (
        None  # cosine of the meaning arm before fusion; None if it did not run
    )
    embedding_model: str | None = None
    retrieval_degraded: tuple[str, ...] = ()

    @classmethod
    def create(
        cls,
        items: tuple[EvidenceItem, ...],
        *,
        omitted_by_budget: int = 0,
        best_similarity: float | None = None,
        embedding_model: str | None = None,
        retrieval_degraded: tuple[str, ...] = (),
    ) -> EvidencePack:
        if [item.id for item in items] != [f"E{n}" for n in range(1, len(items) + 1)]:
            raise InvariantViolationError("Evidence ids must be E1..En in order")
        digest = hashlib.sha256()
        for item in items:
            digest.update(f"{item.id}|{item.version_id}|{item.path}|{item.text}\n".encode())
        return cls(
            items=items,
            content_hash=digest.hexdigest(),
            omitted_by_budget=omitted_by_budget,
            best_similarity=best_similarity,
            embedding_model=embedding_model,
            retrieval_degraded=retrieval_degraded,
        )

    def get(self, evidence_id: str) -> EvidenceItem | None:
        return next((item for item in self.items if item.id == evidence_id), None)

    def __len__(self) -> int:
        return len(self.items)
