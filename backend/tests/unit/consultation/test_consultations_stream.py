"""POST /api/v1/consultations/stream: the same consultation, with its progress as server-sent events."""

import json
from typing import Any

import httpx
import pytest
import structlog

from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from tests.unit.consultation.fakes import SpyGenerator, SpyRetriever, Ticker, build
from tests.unit.consultation.test_ask_question import honest_draft
from tests.unit.consultation.test_consultations_route import CANARY, DNI, client_for

STREAM = "/api/v1/consultations/stream"
JSON = "/api/v1/consultations"


def events_of(response: httpx.Response) -> list[dict[str, Any]]:
    """Every ``data:`` line is one event: a JSON with a ``type`` and no ``event:`` field."""
    lines = [line for line in response.text.split("\n") if line.strip()]
    assert all(line.startswith("data: ") for line in lines), lines
    return [json.loads(line[len("data: ") :]) for line in lines]


def use_case(**kwargs: Any):  # type: ignore[no-untyped-def]
    return build(SpyRetriever(), SpyGenerator(draft=honest_draft()), **kwargs)


@pytest.mark.spec("005-FR-035")
async def test_the_stages_come_first_the_sources_before_drafting_and_one_terminal_event_closes_the_stream() -> (
    None
):
    async with client_for(use_case()) as client:
        response = await client.post(STREAM, json={"question": "¿Cuándo se cancela? DNI 45678912"})

    assert response.status_code == 200
    kinds = [(e["type"], e.get("stage")) for e in events_of(response)]
    assert kinds == [
        ("stage", "redacting"), ("stage", "searching"), ("stage", "reading"), ("sources", None),
        ("stage", "drafting"), ("stage", "validating"), ("answer", None),
    ]  # fmt: skip
    assert [k for k, _ in kinds].count("answer") == 1


@pytest.mark.spec("005-FR-035")
async def test_the_headers_forbid_caching_and_proxy_buffering_so_the_stages_arrive_as_they_happen() -> (
    None
):
    async with client_for(use_case()) as client:
        response = await client.post(STREAM, json={"question": "¿Cuándo se cancela?"})

    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"


@pytest.mark.spec("005-FR-005")
async def test_the_sources_event_carries_citations_only_never_the_text_of_a_passage() -> None:
    async with client_for(use_case()) as client:
        response = await client.post(STREAM, json={"question": "¿Cuándo se cancela?"})

    sources = next(e for e in events_of(response) if e["type"] == "sources")
    assert [s["id"] for s in sources["sources"]] == ["E1", "E2"] and sources["sources"][0][
        "citation"
    ]
    assert (
        "habilitación de un vehículo para prestar" not in response.text.split('"type":"answer"')[0]
    )


@pytest.mark.spec("005-FR-038")
async def test_the_final_result_is_the_same_one_the_json_route_gives() -> None:
    body = {"question": "¿Cuándo se cancela la habilitación?"}
    async with client_for(use_case()) as client:
        streamed = events_of(await client.post(STREAM, json=body))[-1]
        whole = (await client.post(JSON, json=body)).json()

    streamed.pop("type")
    streamed["request_id"] = whole["request_id"] = None  # each request has its own id
    # ... and each result its own receipt to vote with (spec 006): present in both, never the same.
    assert streamed["feedback"]["receipt"] != whole["feedback"]["receipt"]
    streamed["feedback"]["receipt"] = whole["feedback"]["receipt"] = None
    assert streamed == whole


@pytest.mark.spec("005-FR-038")
async def test_an_abstention_ends_the_stream_with_an_abstention_event_not_an_error() -> None:
    async with client_for(build(SpyRetriever(), None)) as client:
        response = await client.post(STREAM, json={"question": "¿Algo?"})

    last = events_of(response)[-1]
    assert (
        response.status_code == 200
        and last["type"] == "abstention"
        and last["abstention"]["reason"] == "provider_failed"
    )
    assert last["answer"] is None and {s["role"] for s in last["sources"]} == {"related"}


@pytest.mark.spec("005-FR-029")
@pytest.mark.parametrize("question", ["", "   ", "x" * 601])
async def test_an_invalid_question_is_an_ordinary_422_and_never_opens_the_stream(
    question: str,
) -> None:
    async with client_for(use_case()) as client:
        response = await client.post(STREAM, json={"question": question})

    assert response.status_code == 422 and response.headers["content-type"].startswith(
        "application/problem+json"
    )
    assert response.json()["code"] == "question_invalid" and "xxxx" not in response.text


@pytest.mark.spec("005-FR-030")
async def test_the_limits_are_an_ordinary_429_with_retry_after_before_the_stream_opens() -> None:
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(4, 1, 100, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )
    async with client_for(use_case(limits=limits, timer=clock)) as client:
        first = await client.post(STREAM, json={"question": "uno"})
        second = await client.post(STREAM, json={"question": "dos"})
    busy = ConsultationLimits(
        LimitSettings(0, 100, 100, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )
    async with client_for(use_case(limits=busy, timer=clock)) as client:
        full = await client.post(STREAM, json={"question": "tres"})

    assert first.status_code == 200
    assert (
        second.status_code == 429
        and second.json()["code"] == "rate_limited"
        and int(second.headers["Retry-After"]) >= 1
    )
    assert full.status_code == 429 and full.json()["code"] == "consultation_busy"


@pytest.mark.spec("005-FR-029")
async def test_an_unexpected_failure_is_one_generic_error_event_and_the_canary_stays_out_of_everything() -> (
    None
):
    retriever = SpyRetriever(error=RuntimeError(f"{CANARY} {DNI} leaked by a dependency"))
    broken = build(retriever, SpyGenerator(draft=honest_draft()))

    structlog.reset_defaults()
    with structlog.testing.capture_logs() as logs:
        async with client_for(broken) as client:
            response = await client.post(STREAM, json={"question": f"{CANARY} DNI {DNI}"})

    last = events_of(response)[-1]
    assert response.status_code == 200 and last == {
        "type": "error",
        "code": "internal_error",
        "message": last["message"],
    }
    assert CANARY not in response.text and DNI not in response.text
    assert CANARY not in repr(logs) and DNI not in repr(logs)
    assert [e["type"] for e in events_of(response)].count("error") == 1


@pytest.mark.spec("005-FR-035")
async def test_the_openapi_document_lists_the_five_typed_events_of_the_stream() -> None:
    async with client_for(use_case()) as client:
        schema = (await client.get("/api/openapi.json")).json()

    names = set(schema["components"]["schemas"])
    assert {
        "StageEventOut",
        "SourcesEventOut",
        "AnswerEventOut",
        "AbstentionEventOut",
        "ErrorEventOut",
    } <= names
    assert (
        "text/event-stream"
        in schema["paths"]["/api/v1/consultations/stream"]["post"]["responses"]["200"]["content"]
    )
