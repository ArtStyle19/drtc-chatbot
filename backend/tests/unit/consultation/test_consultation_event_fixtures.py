"""The streams the browser tests replay are real ones that still match what the backend sends (T056).

They were captured from the backend (``python -m tests.support.capture_streams``). If the contract of the
events changes and they are not captured again, the browser tests would keep passing against a shape that no
longer exists: this fails instead.
"""

import json
from typing import Any

import pytest
from pydantic import TypeAdapter

from drtc_chatbot.contexts.consultation.presentation.http.schemas import ConsultationEventOut
from tests.conftest import REPO_ROOT

CAPTURES = REPO_ROOT / "frontend" / "e2e" / "fixtures" / "consultation-streams.json"
STREAMS: dict[str, str] = json.loads(CAPTURES.read_text(encoding="utf-8"))["streams"]
EVENT = TypeAdapter(ConsultationEventOut)


def payloads(stream: str) -> list[dict[str, Any]]:
    return [
        json.loads(line[len("data: ") :])
        for line in stream.split("\n")
        if line.startswith("data: ")
    ]


def test_every_state_of_the_screen_has_a_capture() -> None:
    assert set(STREAMS) == {
        "answer", "partial", "outOfScope", "outOfScopeWithDni", "insufficientEvidence",
        "unsupportedClaims", "searchDegraded", "providerFailed", "error",
        "followUp", "followUpCombined",
    }  # fmt: skip


@pytest.mark.spec("005-FR-035")
@pytest.mark.parametrize("name", sorted(STREAMS))
def test_each_captured_event_is_exactly_what_the_backend_model_says_today(name: str) -> None:
    events = payloads(STREAMS[name])

    assert events
    for payload in events:
        # Equal after a round trip: a missing field would fail to validate, a field that no longer exists
        # would be dropped and make the two differ.
        assert EVENT.validate_python(payload).model_dump(mode="json") == payload, payload["type"]
    assert events[-1]["type"] in {"answer", "abstention", "error"}
    assert sum(e["type"] in {"answer", "abstention", "error"} for e in events) == 1
