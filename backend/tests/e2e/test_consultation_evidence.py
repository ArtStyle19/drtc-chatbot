"""The evidence adapter over the three real norms: what the model would read for real questions."""

import pytest

from drtc_chatbot.contexts.consultation.application.evidence_pack import EvidencePackBuilder
from drtc_chatbot.contexts.consultation.infrastructure.retrieval_evidence import RetrievalEvidence
from drtc_chatbot.shared_kernel.application import Actor, ActorKind
from tests.e2e.conftest import open_stack

pytestmark = pytest.mark.docker

ACTOR = Actor("test", ActorKind.SERVICE)


async def adapter(container) -> RetrievalEvidence:  # type: ignore[no-untyped-def]
    await container.retrieval_cli.build_index.execute(ACTOR)
    await container.retrieval_cli.embed_passages.run()
    return RetrievalEvidence(
        container.retrieval.search_passages, container.legal_corpus.get_reading_unit
    )


@pytest.mark.spec("005-FR-010")
async def test_a_question_about_vehicle_enablement_brings_the_provisions_that_regulate_it(
    full_corpus: str,
) -> None:
    async with open_stack(full_corpus, embedding_provider="fake") as (_, container):
        evidence = await (await adapter(container)).retrieve(
            ACTOR, "habilitación vehicular para el servicio de transporte", max_units=6
        )

    assert 1 <= len(evidence.units) <= 6
    assert any(node.matched for unit in evidence.units for node in unit.nodes)
    first = next(
        node for node in evidence.units[0].nodes if node.text.strip()
    )  # a heading has a title only
    assert first.text.strip() and first.citation and first.page_start >= 1
    assert (
        first.verification_status.value == "unverified"
    )  # the corpus is not verified yet: never "current"
    assert evidence.embedding_model == "fake-hash-256" and evidence.degraded == ()


@pytest.mark.spec("005-FR-010")
async def test_an_explicit_reference_comes_first_and_the_unit_is_taken_whole(
    full_corpus: str,
) -> None:
    async with open_stack(full_corpus, embedding_provider="fake") as (_, container):
        evidence = await (await adapter(container)).retrieve(ACTOR, "art. 5 Ley 27181", max_units=6)

    first = evidence.units[0]
    assert first.unit_path == "articulo:5"
    assert first.nodes[0].instrument_id == "ley-27181"
    assert all(
        node.matched for node in first.nodes
    )  # asked for by reference: the whole unit counts


@pytest.mark.spec("005-FR-011")
async def test_the_text_is_the_current_one_and_a_pack_never_holds_an_unapplied_replacement(
    full_corpus: str,
) -> None:
    async with open_stack(full_corpus, embedding_provider="fake") as (_, container):
        retrieval = await adapter(container)
        evidence = await retrieval.retrieve(
            ACTOR, "plazo para interponer recursos administrativos", max_units=8
        )
        reading = container.legal_corpus.get_reading_unit
        pack = EvidencePackBuilder(max_chars=24_000).build(evidence)

        replaced = 0
        for item in pack.items:
            unit = await reading.execute(
                ACTOR, item.instrument_id, item.unit_path, version_id=item.version_id
            )
            node = next(n for n in unit.nodes if n.path == item.path)
            assert item.text == node.current.text  # never node.history
            replaced += bool(node.history)
        assert not any(
            "paragraph_replacement_unapplied" in item.review_warnings for item in pack.items
        )

    assert len(pack) >= 1
    assert sum(len(i.text) for i in pack.items) <= 24_000
    assert replaced >= 0
