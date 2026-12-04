"""POST /api/v1/consultations over the three real norms, with the offline demo generator (spec 005)."""

import pytest

from drtc_chatbot.contexts.consultation.domain.quote import find_quote
from drtc_chatbot.shared_kernel.application import Actor, ActorKind
from tests.e2e.conftest import open_stack

pytestmark = pytest.mark.docker

ACTOR = Actor("test", ActorKind.SERVICE)
URL = "/api/v1/consultations"


async def prepared(container) -> None:  # type: ignore[no-untyped-def]
    await container.retrieval_cli.build_index.execute(ACTOR)
    await container.retrieval_cli.embed_passages.run()


@pytest.mark.spec("005-FR-005")
async def test_a_real_question_gets_an_answer_whose_quotes_are_verbatim_in_the_cited_provisions(
    full_corpus: str,
) -> None:
    async with open_stack(full_corpus, embedding_provider="fake", answer_provider="fake") as (
        client,
        container,
    ):
        await prepared(container)

        response = await client.post(
            URL, json={"question": "¿Cuál es el plazo para interponer recursos administrativos?"}
        )
        body = response.json()
        reading = container.legal_corpus.get_reading_unit

        assert response.status_code == 200, response.text
        assert body["outcome"] == "answer" and body["generator"]["demo"] is True
        by_id = {s["id"]: s for s in body["sources"]}
        assert by_id and all(
            s["role"] == "support" and s["may_be_presented_as_current"] is False
            for s in by_id.values()
        )
        checked = 0
        for section in body["answer"]["sections"].values():
            for claim in section:
                for citation in claim["citations"]:
                    source = by_id[citation["source_id"]]
                    unit = await reading.execute(
                        ACTOR,
                        source["instrument_id"],
                        source["unit_path"],
                        version_id=source["version_id"],
                    )
                    node = next(n for n in unit.nodes if n.path == source["path"])
                    assert citation["quote"] and find_quote(citation["quote"], node.current.text)
                    checked += 1
        assert checked >= 2
        for (
            source
        ) in by_id.values():  # the formal citation says the edition and that it is not verified
            formal = source["citation_formal"]
            assert "Edición:" in formal and "no verificada frente a la fuente oficial" in formal
            assert "Fuente:" in formal and "del PDF" in formal
        assert "no se presenta como vigente" in body["answer"]["validity_statement"]


@pytest.mark.spec("005-FR-010")
async def test_a_question_that_names_an_article_cites_that_article(full_corpus: str) -> None:
    async with open_stack(full_corpus, embedding_provider="fake", answer_provider="fake") as (
        client,
        container,
    ):
        await prepared(container)

        body = (await client.post(URL, json={"question": "art. 5 Ley 27181"})).json()

    assert body["outcome"] == "answer"
    assert (
        body["sources"][0]["instrument_id"] == "ley-27181"
        and body["sources"][0]["unit_path"] == "articulo:5"
    )


@pytest.mark.spec("005-FR-027")
async def test_a_dni_in_the_question_is_reported_as_hidden_and_never_comes_back(
    full_corpus: str,
) -> None:
    async with open_stack(full_corpus, embedding_provider="fake", answer_provider="fake") as (
        client,
        container,
    ):
        await prepared(container)

        response = await client.post(
            URL, json={"question": "Mi DNI es 45678912, ¿cómo se habilita un vehículo?"}
        )

    assert response.status_code == 200
    assert response.json()["redactions"] == [{"kind": "dni", "count": 1}]
    assert "45678912" not in response.text


@pytest.mark.spec("005-FR-024")
async def test_without_an_answer_provider_the_sources_found_come_back_as_related(
    full_corpus: str,
) -> None:
    async with open_stack(full_corpus, embedding_provider="fake", answer_provider="none") as (
        client,
        container,
    ):
        await prepared(container)

        body = (await client.post(URL, json={"question": "habilitación vehicular"})).json()

    assert body["outcome"] == "abstention" and body["abstention"]["reason"] == "provider_failed"
    assert body["answer"] is None and body["sources"]
    assert {s["role"] for s in body["sources"]} == {"related"}
    assert body["generator"]["provider"] == "none"


@pytest.mark.spec("005-FR-025")
async def test_without_the_meaning_search_nothing_is_written(full_corpus: str) -> None:
    async with open_stack(full_corpus, embedding_provider="none", answer_provider="fake") as (
        client,
        container,
    ):
        await container.retrieval_cli.build_index.execute(ACTOR)

        body = (await client.post(URL, json={"question": "habilitación vehicular"})).json()

    assert body["abstention"]["reason"] == "search_degraded"
    assert body["answer"] is None and {s["role"] for s in body["sources"]} == {"related"}


@pytest.mark.spec("005-FR-001")
async def test_a_question_longer_than_the_search_box_is_answered_and_keeps_its_reference(
    full_corpus: str,
) -> None:
    # Spec 006, R4: the search accepted 300 characters and a 301-600 character question ended in an error.
    context = (
        " El vehículo fue intervenido en una carretera de la región, el conductor presentó sus descargos por"
        " escrito y la empresa quiere saber qué dice la norma antes de decidir cómo actuar en este caso."
    )
    question = ("¿Qué establece el artículo 99 del RENAT?" + context * 4)[:450]
    async with open_stack(full_corpus, embedding_provider="fake", answer_provider="fake") as (
        client,
        container,
    ):
        await prepared(container)

        response = await client.post(URL, json={"question": question})
        body = response.json()

    assert len(question) == 450
    assert response.status_code == 200, response.text
    assert body["outcome"] == "answer"
    assert any(s["path"].startswith("articulo:99") for s in body["sources"])
