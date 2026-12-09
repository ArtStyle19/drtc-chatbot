"""The follow-up conversations follow their schema and agree with the golden set they are built on (spec 006)."""

import json

import pytest
from jsonschema import Draft202012Validator
from tests.conftest import REPO_ROOT

from drtc_chatbot.contexts.consultation.domain.conversation import History
from drtc_chatbot.contexts.consultation.domain.redaction import redact
from drtc_chatbot.contexts.consultation.domain.reformulation import check_reformulation

DATASETS = REPO_ROOT / "evaluation" / "datasets"


def _lines(name: str) -> list[dict]:  # type: ignore[type-arg]
    text = (DATASETS / name).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


CASES = _lines("follow-ups.jsonl")
GOLDEN = {case["id"]: case for case in _lines("golden-v1.jsonl")}
SCHEMA = json.loads((DATASETS / "follow-ups.schema.json").read_text(encoding="utf-8"))


@pytest.mark.spec("006-FR-021")
def test_every_conversation_follows_the_schema_ids_are_unique_and_all_are_drafts() -> None:
    validator = Draft202012Validator(SCHEMA)

    problems = [(c["id"], e.message) for c in CASES for e in validator.iter_errors(c)]

    assert problems == []
    assert len({c["id"] for c in CASES}) == len(CASES) >= 15
    assert {c["review_status"] for c in CASES} == {
        "draft"
    }  # the reviewer approves them, not the team


@pytest.mark.spec("006-FR-021")
def test_the_expected_provisions_are_those_of_the_golden_question_the_follow_up_stands_for() -> (
    None
):
    for case in CASES:
        target = GOLDEN[case["based_on"][-1]]
        expected = [
            {"version_id": c["version_id"], "path": c["path"]}
            for c in target["expected"]["citations"]
        ]

        assert case["expected"] == expected, case["id"]
        assert target["answerable"], case["id"]
        for turn, source in zip(case["turns"], case["based_on"][:-1], strict=True):
            assert turn["question"] == GOLDEN[source]["question"], case["id"]


@pytest.mark.spec("006-FR-003")
def test_every_expected_standalone_question_passes_the_reformulation_rule() -> None:
    # Otherwise the ideal analyzer of the gate would be refused by the very rule it is meant to measure.
    for case in CASES:
        history = History.create([(t["question"], t["conclusion"]) for t in case["turns"]])
        verdict = check_reformulation(case["standalone"], redact(case["question"]).text, history)

        assert verdict.cause is None, case["id"]
