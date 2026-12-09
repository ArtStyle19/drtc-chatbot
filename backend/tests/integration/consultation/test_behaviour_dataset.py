"""The behaviour cases follow their schema and cover what spec 005 promised (FR-044)."""

import json
from collections import Counter

import pytest
from jsonschema import Draft202012Validator
from tests.conftest import REPO_ROOT

from drtc_chatbot.contexts.consultation.domain.question import MAX_QUESTION_CHARS
from drtc_chatbot.contexts.consultation.domain.redaction import redact

DATASETS = REPO_ROOT / "evaluation" / "datasets"
CASES = [
    json.loads(line)
    for line in (DATASETS / "answers-behaviour.jsonl").read_text(encoding="utf-8").splitlines()
    if line.strip()
]
SCHEMA = json.loads((DATASETS / "answers-behaviour.schema.json").read_text(encoding="utf-8"))


@pytest.mark.spec("005-FR-044")
def test_every_case_follows_the_schema_and_ids_are_unique() -> None:
    validator = Draft202012Validator(SCHEMA)

    problems = [
        (case["id"], error.message) for case in CASES for error in validator.iter_errors(case)
    ]

    assert problems == []
    assert len({case["id"] for case in CASES}) == len(CASES)


@pytest.mark.spec("005-FR-044")
def test_the_promised_kinds_are_covered() -> None:
    kinds = Counter(case["kind"] for case in CASES)

    assert len(CASES) >= 12
    assert kinds["pii"] >= 3 and kinds["near_miss"] >= 3 and kinds["comparison"] >= 2
    assert (
        kinds["long"] == 1 and kinds["nonexistent_reference"] == 1 and kinds["historical_date"] == 1
    )


@pytest.mark.spec("005-FR-044")
def test_what_the_pii_cases_expect_to_hide_is_what_the_redaction_really_hides() -> None:
    for case in (c for c in CASES if c["kind"] == "pii"):
        found = sorted(r.kind.value for r in redact(case["question"]).redactions)

        assert found == sorted(case["expect"]["redacted_kinds"]), case["id"]


@pytest.mark.spec("005-FR-044")
def test_the_long_case_is_just_over_the_limit() -> None:
    (long_case,) = (c for c in CASES if c["kind"] == "long")

    assert len(long_case["question"]) == MAX_QUESTION_CHARS + 1
    assert long_case["expect"]["outcome"] == "rejected"


def test_the_cases_are_drafts_until_a_legal_reviewer_approves_them() -> None:
    assert {case["review_status"] for case in CASES} == {"draft"}
