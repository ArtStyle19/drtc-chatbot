"""POST /api/v1/consultations without a database: the real app, scripted evidence and generator."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
import pytest
import structlog

from drtc_chatbot.bootstrap.container import ConsultationModule
from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion
from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.entrypoints.http.app import create_app
from tests.conftest import make_settings
from tests.unit.consultation.fakes import SpyGenerator, SpyRetriever, Ticker, build
from tests.unit.consultation.test_ask_question import honest_draft

CANARY = "QZXCANARY"
DNI = "45678912"


@asynccontextmanager
async def client_for(use_case: AskQuestion) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(make_settings())
    app.state.consultation = ConsultationModule(ask_question=use_case)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as client:
        yield client
    await app.state.container.aclose()


def default_use_case(**kwargs) -> AskQuestion:  # type: ignore[no-untyped-def]
    return build(SpyRetriever(), SpyGenerator(draft=honest_draft()), **kwargs)


@pytest.mark.spec("005-FR-005")
async def test_a_question_gets_a_validated_answer_with_the_servers_citations() -> None:
    async with client_for(default_use_case()) as client:
        response = await client.post(
            "/api/v1/consultations", json={"question": f"¿Cuándo se cancela? DNI {DNI}"}
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["outcome"] == "answer" and body["abstention"] is None
    assert body["request_id"] and body["redactions"] == [{"kind": "dni", "count": 1}]
    assert body["generator"] == {"provider": "fake", "model": "fake", "demo": False}
    claim = body["answer"]["sections"]["conclusion"][0]
    assert claim["citations"] == [
        {"source_id": "E1", "quote": "se cancela por el incumplimiento de las condiciones técnicas"}
    ]
    assert (
        body["sources"][0]["id"] == "E1"
        and body["sources"][0]["citation"] == "ds-017-2009-mtc, articulo:70"
    )
    assert (
        body["sources"][0]["may_be_presented_as_current"] is False
        and body["sources"][0]["role"] == "support"
    )
    assert body["sources"][0]["citation_formal"].endswith("(edición no verificada).")
    assert "no se presenta como vigente" in body["answer"]["validity_statement"]
    assert body["answer"]["evidence_state"] == {"cited": 1, "verified_current": 0, "unverified": 1}
    assert body["answer"]["disclaimer"].startswith("Herramienta orientativa")
    assert DNI not in response.text


@pytest.mark.spec("005-FR-005")
async def test_an_abstention_is_a_200_with_its_own_cause_and_no_answer() -> None:
    from drtc_chatbot.contexts.consultation.domain.answer import DraftAnswer, Outcome

    use_case = build(SpyRetriever(), SpyGenerator(draft=DraftAnswer(Outcome.OUT_OF_SCOPE)))
    async with client_for(use_case) as client:
        response = await client.post(
            "/api/v1/consultations", json={"question": "¿Cómo declaro el impuesto a la renta?"}
        )

    body = response.json()
    assert response.status_code == 200
    assert (body["outcome"], body["answer"], body["sources"]) == ("abstention", None, [])
    assert (
        body["abstention"]["reason"] == "out_of_scope"
        and "Ley 27181" in body["abstention"]["message"]
    )


@pytest.mark.spec("005-FR-029")
@pytest.mark.parametrize("question", ["", "   ", "x" * 601])
async def test_an_invalid_question_is_a_422_question_invalid_that_never_repeats_it(
    question: str,
) -> None:
    async with client_for(default_use_case()) as client:
        response = await client.post("/api/v1/consultations", json={"question": question})

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "question_invalid"
    assert "xxxx" not in response.text


@pytest.mark.spec("005-FR-029")
async def test_a_malformed_body_is_a_validation_error_without_echo() -> None:
    async with client_for(default_use_case()) as client:
        missing = await client.post("/api/v1/consultations", json={"other": CANARY})
        wrong_type = await client.post("/api/v1/consultations", json={"question": [CANARY]})
        in_the_url = await client.post(
            f"/api/v1/consultations?question={CANARY}", json={"question": "hola"}
        )

    assert missing.status_code == wrong_type.status_code == 422
    assert CANARY not in missing.text and CANARY not in wrong_type.text
    assert (
        in_the_url.status_code == 200
    )  # a query parameter is not part of the contract: it is ignored


@pytest.mark.spec("005-FR-030")
async def test_the_rate_limit_is_a_429_with_retry_after() -> None:
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(4, 1, 100, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )
    async with client_for(default_use_case(limits=limits, timer=clock)) as client:
        first = await client.post(
            "/api/v1/consultations",
            json={"question": "hola uno"},
            headers={"X-Session-Id": "5f0a4c1e-8f6b-4a53-9a3e-0b7a1c2d3e4f"},
        )
        second = await client.post(
            "/api/v1/consultations",
            json={"question": "hola dos"},
            headers={"X-Session-Id": "5f0a4c1e-8f6b-4a53-9a3e-0b7a1c2d3e4f"},
        )

    assert first.status_code == 200
    assert second.status_code == 429 and second.json()["code"] == "rate_limited"
    assert int(second.headers["Retry-After"]) >= 1


@pytest.mark.spec("005-FR-030")
@pytest.mark.parametrize(
    ("settings", "code"), [(LimitSettings(0, 100, 1000, 0.10, 5.0), "consultation_busy")]
)
async def test_too_many_simultaneous_consultations_is_a_429_consultation_busy(
    settings: LimitSettings, code: str
) -> None:
    clock = Ticker()
    limits = ConsultationLimits(settings, monotonic=clock, today=lambda: "d")
    async with client_for(default_use_case(limits=limits, timer=clock)) as client:
        response = await client.post("/api/v1/consultations", json={"question": "hola"})

    assert response.status_code == 429 and response.json()["code"] == code


@pytest.mark.spec("005-FR-030")
async def test_the_daily_cap_is_a_429_daily_cap_reached() -> None:
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(4, 100, 1000, 0.10, 0.001), monotonic=clock, today=lambda: "d"
    )
    limits.record_spend(1.0)
    async with client_for(default_use_case(limits=limits, timer=clock)) as client:
        response = await client.post("/api/v1/consultations", json={"question": "hola"})

    assert response.status_code == 429 and response.json()["code"] == "daily_cap_reached"


@pytest.mark.spec("005-FR-029")
async def test_an_unexpected_failure_is_a_500_with_a_generic_message_and_the_canary_stays_out_of_the_logs() -> (
    None
):
    retriever = SpyRetriever(error=RuntimeError(f"{CANARY} {DNI} leaked by a dependency"))
    use_case = build(retriever, SpyGenerator(draft=honest_draft()))

    with structlog.testing.capture_logs() as logs:
        async with client_for(use_case) as client:
            response = await client.post(
                "/api/v1/consultations", json={"question": f"{CANARY} DNI {DNI}"}
            )

    assert response.status_code == 500 and response.json()["code"] == "internal_error"
    assert CANARY not in response.text and DNI not in response.text
    assert CANARY not in repr(logs) and DNI not in repr(logs)


@pytest.mark.spec("005-FR-031")
async def test_a_disconnected_client_cancels_the_provider_call() -> None:
    generator = SpyGenerator(draft=honest_draft(), delay=30.0)
    use_case = build(SpyRetriever(), generator)
    from drtc_chatbot.contexts.consultation.presentation.http.router import last_event

    @dataclass
    class Request:
        gone: bool = False

        async def is_disconnected(self) -> bool:
            return self.gone

    request = Request()
    stream = use_case.execute(
        __import__("tests.unit.consultation.fakes", fromlist=["ACTOR"]).ACTOR, "¿habilitación?"
    )
    waiting = asyncio.ensure_future(last_event(stream, request))  # type: ignore[arg-type]
    await asyncio.sleep(0.1)
    assert generator.received  # the call to the provider is in flight
    request.gone = True

    assert await asyncio.wait_for(waiting, timeout=3) is None
    assert generator.cancelled


@pytest.mark.spec("006-FR-001")
async def test_a_follow_up_with_its_conversation_comes_back_with_how_it_was_understood() -> None:
    from tests.unit.consultation.fakes import SpyAnalyzer

    rewrite = "¿Se puede apelar la cancelación de la habilitación?"
    use_case = default_use_case(analyzer=SpyAnalyzer(text=rewrite))
    body = {
        "question": "¿Y se puede apelar?",
        "history": [
            {"question": "¿Cuándo se cancela la habilitación?", "conclusion": "Se cancela."}
        ],
    }
    async with client_for(use_case) as client:
        response = await client.post("/api/v1/consultations", json=body)

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["question"] == {
        "asked": "¿Y se puede apelar?",
        "used": rewrite,
        "mode": "reformulated",
        "cause": None,
    }
    assert result["feedback"]["receipt"].count(".") == 1
    assert result["feedback"]["expires_at"]


@pytest.mark.spec("006-FR-001")
@pytest.mark.parametrize(
    "history",
    [
        [{"question": "¿Algo?", "conclusion": None}] * 4,
        [{"question": f"{CANARY} " + "x" * 700, "conclusion": None}],
        [{"question": "¿Algo?", "conclusion": f"{CANARY} " + "y" * 1300}],
    ],
)
async def test_a_conversation_outside_its_limits_is_a_422_that_never_repeats_it(
    history: list[dict[str, object]],
) -> None:
    async with client_for(default_use_case()) as client:
        for route in ("/api/v1/consultations", "/api/v1/consultations/stream"):
            response = await client.post(route, json={"question": "¿Y?", "history": history})

            assert response.status_code == 422
            assert response.json()["code"] == "history_invalid"
            assert CANARY not in response.text
