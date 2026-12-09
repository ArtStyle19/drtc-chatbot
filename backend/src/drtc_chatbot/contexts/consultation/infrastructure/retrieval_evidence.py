"""EvidenceRetriever adapter: the search of ``retrieval`` plus the reading units of ``legal_corpus``.

The ONLY place of the consultation that knows the other contexts (import-linter enforces it). Two rules of the
constitution live here: only the CURRENT text of a provision is taken (``ReadingNode.current``, never its
``history``: replaced text is not in force), and the citation the person sees is the one the corpus wrote.
"""

from collections.abc import Sequence

import structlog

from drtc_chatbot.contexts.consultation.application.dto import (
    RetrievedEvidence,
    RetrievedNode,
    RetrievedUnit,
)
from drtc_chatbot.contexts.consultation.domain.evidence import Verification
from drtc_chatbot.contexts.legal_corpus.api import GetReadingUnit, ReadingNode, ReadingUnit
from drtc_chatbot.contexts.retrieval.api import SearchMode, SearchPassages, SearchResult
from drtc_chatbot.shared_kernel.application import Actor
from drtc_chatbot.shared_kernel.domain import NotFoundError

logger = structlog.get_logger(__name__)


class RetrievalEvidence:
    def __init__(
        self,
        search: SearchPassages,
        reading: GetReadingUnit,
        *,
        mode: SearchMode = SearchMode.HYBRID,
    ) -> None:
        self._search = search
        self._reading = reading
        self._mode = mode  # lexical is for evaluations that must not call the embeddings provider

    async def retrieve(self, actor: Actor, question: str, *, max_units: int) -> RetrievedEvidence:
        response = await self._search.execute(actor, question, limit=max_units, mode=self._mode)
        units: list[RetrievedUnit] = []
        for result in response.results[:max_units]:
            try:
                unit = await self._reading.execute(
                    actor, result.instrument_id, result.unit_path, version_id=result.version_id
                )
            except NotFoundError:
                logger.warning("evidence_unit_missing", instrument=result.instrument_id)
                continue  # the unit disappeared between the search and the reading
            units.append(self._unit(result, unit))
        return RetrievedEvidence(
            units=tuple(units),
            best_similarity=response.best_similarity,
            embedding_model=response.embedding_model,
            degraded=response.degraded,
        )

    @staticmethod
    def _unit(result: SearchResult, unit: ReadingUnit) -> RetrievedUnit:
        asked_for_the_whole_unit = "reference" in result.via and result.path == result.unit_path
        matched = {result.path, *(m.path for m in result.matched)}
        status = Verification.parse(str(unit.edition.verification_status.value))
        return RetrievedUnit(
            unit_path=unit.unit_path,
            nodes=tuple(
                _retrieved_node(
                    unit, node, status, matched=asked_for_the_whole_unit or node.path in matched
                )
                for node in unit.nodes
            ),
        )


def _retrieved_node(
    unit: ReadingUnit, node: ReadingNode, status: Verification, *, matched: bool
) -> RetrievedNode:
    edition = unit.edition
    return RetrievedNode(
        instrument_id=edition.instrument_id,
        instrument_short_name=edition.short_name,
        version_id=edition.version_id,
        edition_label=edition.edition_label,
        verification_status=status,
        path=node.path,
        unit_path=unit.unit_path,
        kind=str(node.kind.value),
        label=node.label,
        text=node.current.text,  # the CURRENT text: never node.history
        page_start=node.current.page_start,
        page_end=node.current.page_end,
        citation=node.current.citation.short,
        citation_formal=node.current.citation.formal,
        review_warnings=tuple(warning.code for warning in node.warnings),
        matched=matched,
    )


class ExpectedUnitsInjector:
    """EvidenceRetriever for the ORACLE of the evaluation: the expected provisions are guaranteed to be read.

    The gate must tell apart a failure of the retrieval (measured on its own) from a failure of the validator, so
    the ideal generator is handed the units the golden set expects, whatever the search found.
    """

    def __init__(
        self,
        inner: RetrievalEvidence,
        reading: GetReadingUnit,
        expected: Sequence[tuple[str, str]],
    ) -> None:
        self._inner = inner
        self._reading = reading
        self._expected = tuple(expected)  # (version_id, path)

    async def retrieve(self, actor: Actor, question: str, *, max_units: int) -> RetrievedEvidence:
        found = await self._inner.retrieve(actor, question, max_units=max_units)
        injected: list[RetrievedUnit] = []
        for version_id, path in self._expected:
            try:
                unit = await self._reading.execute(
                    actor, version_id.split("@", maxsplit=1)[0], path, version_id=version_id
                )
            except NotFoundError:
                continue
            status = Verification.parse(str(unit.edition.verification_status.value))
            nodes = tuple(
                _retrieved_node(
                    unit,
                    node,
                    status,
                    matched=node.path == path or node.path.startswith(path + "/"),
                )
                for node in unit.nodes
            )
            injected.append(RetrievedUnit(unit.unit_path, nodes))
        seen = {(u.nodes[0].version_id, u.unit_path) for u in injected if u.nodes}
        rest = tuple(
            u
            for u in found.units
            if not u.nodes or (u.nodes[0].version_id, u.unit_path) not in seen
        )
        return RetrievedEvidence(
            units=(*injected, *rest),
            best_similarity=found.best_similarity,
            embedding_model=found.embedding_model,
            degraded=found.degraded,
        )
