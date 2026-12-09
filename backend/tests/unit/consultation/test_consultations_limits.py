"""Careless use must not bring the service down or spend without limit (T054, SC-011)."""

import asyncio

import pytest

from drtc_chatbot.contexts.consultation.application.limits import ConsultationLimits, LimitSettings
from drtc_chatbot.contexts.consultation.domain.errors import (
    ConsultationBusyError,
    GenerationFailure,
    GenerationUnavailableError,
    RateLimitedError,
)
from tests.unit.consultation.fakes import ACTOR, SpyGenerator, SpyRetriever, Ticker, build
from tests.unit.consultation.test_ask_question import honest_draft
from tests.unit.consultation.test_consultations_route import client_for

URL = "/api/v1/consultations"


@pytest.mark.spec("005-FR-030")
async def test_ten_simultaneous_consultations_with_four_slots_let_four_through_and_refuse_six() -> (
    None
):
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(4, 1000, 1000, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )
    slow = SpyGenerator(draft=honest_draft(), delay=0.3)
    async with client_for(build(SpyRetriever(), slow, limits=limits, timer=clock)) as client:
        responses = await asyncio.gather(
            *(client.post(URL, json={"question": f"pregunta {n}"}) for n in range(10))
        )

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [200] * 4 + [429] * 6
    assert {r.json()["code"] for r in responses if r.status_code == 429} == {"consultation_busy"}
    assert len(slow.received) == 4  # the refused ones never reached the provider
    assert limits.running == 0  # and every slot came back


@pytest.mark.spec("005-FR-030")
async def test_a_runaway_loop_from_one_session_is_stopped_by_the_session_limit_while_others_keep_working() -> (
    None
):
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(4, 6, 1000, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )
    async with client_for(
        build(SpyRetriever(), SpyGenerator(draft=honest_draft()), limits=limits, timer=clock)
    ) as client:
        mine = [
            (
                await client.post(
                    URL,
                    json={"question": "hola"},
                    headers={"X-Session-Id": "5f0a4c1e-8f6b-4a53-9a3e-0b7a1c2d3e4f"},
                )
            ).status_code
            for _ in range(8)
        ]
        other = await client.post(
            URL,
            json={"question": "hola"},
            headers={"X-Session-Id": "6a1b5d2f-9a7c-4b64-8b4f-1c8b2d3e4f50"},
        )

    assert mine == [200] * 6 + [429] * 2
    assert other.status_code == 200


@pytest.mark.spec("005-SC-011")
@pytest.mark.parametrize("failure", list(GenerationFailure))
async def test_whatever_goes_wrong_with_the_provider_the_person_gets_the_sources_with_a_notice_never_a_technical_error(
    failure: GenerationFailure,
) -> None:
    generator = SpyGenerator(error=GenerationUnavailableError(failure))
    async with client_for(build(SpyRetriever(), generator)) as client:
        response = await client.post(URL, json={"question": "¿Cuándo se cancela la habilitación?"})

    body = response.json()
    assert response.status_code == 200
    assert body["outcome"] == "abstention" and body["abstention"]["reason"] == "provider_failed"
    assert body["sources"] and {s["role"] for s in body["sources"]} == {"related"}
    assert "provider" not in body["abstention"]["message"].lower().replace(
        "proveedor", ""
    )  # no English or stack text


@pytest.mark.spec("005-SC-011")
async def test_without_any_provider_configured_the_answer_is_the_sources_with_a_notice() -> None:
    async with client_for(build(SpyRetriever(), None)) as client:
        body = (await client.post(URL, json={"question": "¿Cuándo se cancela?"})).json()

    assert (
        body["abstention"]["reason"] == "provider_failed"
        and body["generator"]["provider"] == "none"
    )
    assert len(body["sources"]) == 2


@pytest.mark.spec("005-FR-030")
async def test_a_model_too_expensive_for_the_cap_is_not_called_and_the_person_still_gets_the_sources() -> (
    None
):
    generator = SpyGenerator(
        draft=honest_draft(), external=True, provider="openai", model="gpt-6.2-astra"
    )
    async with client_for(build(SpyRetriever(), generator)) as client:
        body = (await client.post(URL, json={"question": "¿Cuándo se cancela?"})).json()

    assert generator.received == []
    assert body["abstention"]["reason"] == "provider_failed" and body["sources"]


@pytest.mark.spec("005-FR-030")
async def test_a_consultation_refused_because_the_service_is_busy_does_not_use_up_the_persons_rate() -> (
    None
):
    clock = Ticker()
    limits = ConsultationLimits(
        LimitSettings(1, 2, 100, 0.10, 5.0), monotonic=clock, today=lambda: "d"
    )
    use_case = build(SpyRetriever(), SpyGenerator(draft=honest_draft()), limits=limits, timer=clock)

    with limits.slot():  # somebody else holds the only slot
        for _ in range(5):
            with pytest.raises(ConsultationBusyError):
                use_case.prepare(ACTOR, "¿habilitación?")

    use_case.prepare(ACTOR, "¿habilitación?")  # the person still has their two a minute
    use_case.prepare(ACTOR, "¿habilitación?")
    with pytest.raises(RateLimitedError):
        use_case.prepare(ACTOR, "¿habilitación?")
