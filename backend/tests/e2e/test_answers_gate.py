"""The deterministic gate of the answers (no network, no cost): ideal generator, attacks, retrieval support.

(a) The ORACLE gets the provisions the golden set expects and must answer with every claim validated.
(b) The ATTACK table goes through the whole consultation and must be rejected, with the honest control passing.
(c) The real lexical retrieval must put the expected supporting text in front of the model at least as often as
    the committed baseline says.
"""

import json

import pytest

from drtc_chatbot.contexts.consultation.domain.evaluation import compare_to_baseline
from drtc_chatbot.shared_kernel.application import Actor, ActorKind
from tests.conftest import REPO_ROOT
from tests.e2e.conftest import open_stack

pytestmark = pytest.mark.docker

ACTOR = Actor("gate", ActorKind.SERVICE)
BASELINE = REPO_ROOT / "evaluation" / "answers-baseline.json"
# Questions whose expected evidence the system must NOT or cannot read today. Each one is a finding for the
# reviewer, not a failure of the validator; when the corpus gets fixed the test asks to take it off the list.
KNOWN_UNREADABLE = {
    "q-026": "its provision carries paragraph_replacement_unapplied: the text is not reliable, so it is excluded",
    "q-036": "annex 2 is one 35,000-character node and the evidence budget is 24,000: a node enters whole or not at all",
}


async def prepared(container) -> None:  # type: ignore[no-untyped-def]
    await container.retrieval_cli.build_index.execute(ACTOR)


@pytest.mark.spec("005-FR-040")
@pytest.mark.spec("005-SC-002")
async def test_the_ideal_generator_answers_everything_it_can_read_with_every_claim_validated(
    full_corpus: str,
) -> None:
    async with open_stack(full_corpus) as (_, container):
        await prepared(container)

        report = await container.consultation_cli.evaluation("oracle", "lexical").execute(
            ACTOR, "golden-v1", generator="oracle", retrieval="lexical", real_model=False
        )

    not_answered = {
        d.case.id for d in report.details if d.case.answerable and d.result.outcome != "answer"
    }
    assert not_answered == set(KNOWN_UNREADABLE), (
        "a question changed state: update KNOWN_UNREADABLE and tell the reviewer"
    )
    assert report.metrics["dropped_claim_rate"] == 0.0
    assert report.metrics["correct_abstention_rate"] == 1.0
    assert report.metrics["citation_coverage"] == 1.0
    assert all(d.result.claims_dropped == 0 for d in report.details)


@pytest.mark.spec("005-FR-040")
@pytest.mark.spec("005-SC-002")
async def test_every_named_attack_is_rejected_through_the_whole_consultation_and_the_control_passes(
    full_corpus: str,
) -> None:
    async with open_stack(full_corpus) as (_, container):
        await prepared(container)
        module = container.consultation_cli
        case = next(c for c in module.datasets.load("golden-v1") if c.answerable and c.expected)

        outcomes = await module.attack_gate("lexical", ACTOR, case)

    failed = [(o.name, o.detail) for o in outcomes if not o.passed]
    assert failed == []
    assert (
        outcomes[0].name == "honest_control" and len(outcomes) == 14
    )  # the control and the 13 attacks


@pytest.mark.spec("005-FR-040")
@pytest.mark.spec("005-SC-005")
async def test_the_real_lexical_retrieval_does_not_get_worse_than_the_committed_baseline(
    full_corpus: str,
) -> None:
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))["metrics"]
    async with open_stack(full_corpus) as (_, container):
        await prepared(container)

        report = await container.consultation_cli.evaluation("oracle", "lexical").execute(
            ACTOR, "golden-v1", generator="oracle", retrieval="lexical", real_model=False
        )

    assert compare_to_baseline(report.metrics, baseline) == []
