"""GoldenCaseSource adapter: the golden set (through ``retrieval.api``) and the behaviour cases (``.jsonl``)."""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from drtc_chatbot.contexts.consultation.application.followup_evaluation import FollowUpCase
from drtc_chatbot.contexts.consultation.domain.evaluation import EvalCase, ExpectedProvision
from drtc_chatbot.contexts.retrieval.api import load_golden_questions
from drtc_chatbot.shared_kernel.domain import InvariantViolationError

BEHAVIOUR_DATASET = "answers-behaviour"
FOLLOW_UPS_DATASET = "follow-ups"


class EvaluationDatasets:
    """``golden-v1`` (61 questions, owned by the retrieval evaluation) and ``answers-behaviour`` (this spec's)."""

    def __init__(self, evaluation_dir: Path) -> None:
        self._dir = evaluation_dir / "datasets"

    def load_follow_ups(self) -> Sequence[FollowUpCase]:
        """The test conversations of spec 006 (``follow-ups.jsonl``)."""
        path = self._dir / f"{FOLLOW_UPS_DATASET}.jsonl"
        cases: list[FollowUpCase] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cases.append(
                FollowUpCase(
                    id=row["id"],
                    turns=tuple((t["question"], t["conclusion"]) for t in row["turns"]),
                    question=row["question"],
                    standalone=row["standalone"],
                    expected=tuple((e["version_id"], e["path"]) for e in row["expected"]),
                    review_status=row["review_status"],
                )
            )
        return cases

    def load(self, dataset: str) -> Sequence[EvalCase]:
        if dataset == BEHAVIOUR_DATASET:
            return self._behaviour(self._dir / f"{dataset}.jsonl")
        return self._golden(self._dir / f"{dataset}.jsonl")

    @staticmethod
    def _golden(path: Path) -> Sequence[EvalCase]:
        return [
            EvalCase(
                id=q.id,
                question=q.text,
                kind="golden",
                review_status=q.review_status,
                answerable=q.answerable,
                expected=tuple(
                    ExpectedProvision(c.version_id, c.path)
                    for c in q.citations
                    if c.path is not None
                ),
                supporting_texts=tuple(c.supporting_text for c in q.citations if c.supporting_text),
            )
            for q in load_golden_questions(path)
        ]

    @staticmethod
    def _behaviour(path: Path) -> Sequence[EvalCase]:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError as error:
            raise InvariantViolationError(f"Behaviour cases not found: {path}") from error
        cases = [
            EvaluationDatasets._behaviour_case(json.loads(line)) for line in lines if line.strip()
        ]
        if len({c.id for c in cases}) != len(cases):
            raise InvariantViolationError(f"Duplicated case ids in {path.name}")
        return cases

    @staticmethod
    def _behaviour_case(raw: dict[str, Any]) -> EvalCase:
        try:
            expect = raw["expect"]
            return EvalCase(
                id=raw["id"],
                question=raw["question"],
                kind=raw["kind"],
                review_status=raw["review_status"],
                answerable=False,
                expect_outcome=expect["outcome"],
                expect_reason=expect.get("reason"),
                expect_redacted=tuple(expect["redacted_kinds"])
                if "redacted_kinds" in expect
                else None,
                needs_real_model=bool(raw["needs_real_model"]),
            )
        except KeyError as error:
            raise InvariantViolationError(f"A behaviour case lacks the field {error}") from error
