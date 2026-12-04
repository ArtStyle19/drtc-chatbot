"""The deterministic gate of the follow-ups (spec 006; no network, no cost).

(a) Searching a follow-up the way the application would, with the ideal rewrite and with both questions
    together, must not get worse than the committed baseline.
(b) Every way a rewrite can go wrong must end in the two questions searched together, never as proposed.
"""

import json

import pytest

from drtc_chatbot.contexts.consultation.application.followup_evaluation import compare_follow_ups
from drtc_chatbot.contexts.consultation.domain.evaluation import DEFAULT_TOLERANCE
from drtc_chatbot.contexts.consultation.infrastructure.attack_gate import run_analyzer_attacks
from drtc_chatbot.contexts.consultation.infrastructure.fake_analyzers import AnalyzerAttack
from drtc_chatbot.shared_kernel.application import Actor, ActorKind
from tests.conftest import REPO_ROOT
from tests.e2e.conftest import open_stack

ACTOR = Actor("gate", ActorKind.SERVICE)
BASELINE = json.loads((REPO_ROOT / "evaluation" / "follow-ups-baseline.json").read_text("utf-8"))


@pytest.mark.docker
@pytest.mark.spec("006-FR-022")
@pytest.mark.parametrize("analyzer", ["oracle", "combined", "none"])
async def test_searching_follow_ups_does_not_get_worse_than_the_baseline(
    full_corpus: str, analyzer: str
) -> None:
    async with open_stack(full_corpus) as (_, container):
        await container.retrieval_cli.build_index.execute(ACTOR)
        report = await container.consultation_cli.follow_ups(analyzer, "lexical").execute(
            ACTOR, label=analyzer, retrieval="lexical"
        )

    baseline = BASELINE["entries"][f"{analyzer}/lexical"]["metrics"]
    assert report.metrics["conversations"] == baseline["conversations"]
    assert compare_follow_ups(report.metrics, baseline, tolerance=DEFAULT_TOLERANCE) == []


@pytest.mark.spec("006-FR-023")
@pytest.mark.spec("006-SC-003")
async def test_every_bad_rewrite_is_caught_and_the_honest_one_is_used() -> None:
    outcomes = await run_analyzer_attacks()

    assert [o.name for o in outcomes] == [
        "follow_up_honest_control",
        *(f"follow_up_{attack.value}" for attack in AnalyzerAttack),
    ]
    assert [o for o in outcomes if not o.passed] == []
