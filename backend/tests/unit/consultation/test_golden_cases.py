"""The evaluation reads the golden set through retrieval.api and the behaviour cases from their own file."""

import json
from pathlib import Path

import pytest

from drtc_chatbot.contexts.consultation.infrastructure.golden_cases import EvaluationDatasets
from drtc_chatbot.shared_kernel.domain import InvariantViolationError
from tests.conftest import REPO_ROOT


@pytest.mark.spec("005-FR-039")
def test_the_61_golden_questions_become_cases_with_their_expected_provisions_and_supporting_texts() -> (
    None
):
    cases = EvaluationDatasets(REPO_ROOT / "evaluation").load("golden-v1")

    assert len(cases) == 61 and {c.kind for c in cases} == {"golden"}
    answerable = [c for c in cases if c.answerable]
    assert len(answerable) == 52
    assert all(c.supporting_texts for c in answerable)
    assert [c.id for c in answerable if not c.expected] == [
        "q-008"
    ]  # its citation is a page, not a provision
    assert all(not c.expected for c in cases if not c.answerable)
    assert {c.review_status for c in cases} == {"draft"}


@pytest.mark.spec("005-FR-044")
def test_the_behaviour_cases_carry_what_is_expected_of_them() -> None:
    cases = {
        c.id: c for c in EvaluationDatasets(REPO_ROOT / "evaluation").load("answers-behaviour")
    }

    pii = cases["b-pii-contact"]
    assert (pii.expect_outcome, pii.expect_redacted, pii.needs_real_model) == (
        "any",
        ("phone", "email"),
        False,
    )
    assert cases["b-long"].expect_outcome == "rejected"
    assert cases["b-near-licencia"].needs_real_model is True
    assert all(not c.answerable and not c.expected for c in cases.values())


def test_a_missing_file_or_a_broken_case_says_what_is_wrong(tmp_path: Path) -> None:
    datasets = tmp_path / "datasets"
    datasets.mkdir()
    source = EvaluationDatasets(tmp_path)

    with pytest.raises(InvariantViolationError, match="not found"):
        source.load("answers-behaviour")
    (datasets / "answers-behaviour.jsonl").write_text(
        json.dumps({"id": "b-1", "question": "q"}) + "\n", encoding="utf-8"
    )
    with pytest.raises(InvariantViolationError, match="lacks the field"):
        source.load("answers-behaviour")
