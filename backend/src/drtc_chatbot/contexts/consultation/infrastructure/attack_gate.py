"""The deterministic attack gate: every named attack goes through the WHOLE consultation and must be rejected.

An honest answer (the control) must pass, and each attack is that same answer with one defect, so a rejection
proves the defect was caught and not that everything gets rejected. Nothing here uses the network or money.
"""

from collections.abc import Callable
from dataclasses import dataclass

from drtc_chatbot.contexts.consultation.application.dto import RetrievedEvidence
from drtc_chatbot.contexts.consultation.application.run_answer_evaluation import (
    EvaluationRig,
    RecordingPackBuilder,
    run_case,
)
from drtc_chatbot.contexts.consultation.domain.evaluation import EvalCase
from drtc_chatbot.contexts.consultation.domain.evidence import EvidencePack
from drtc_chatbot.contexts.consultation.infrastructure.attacks import ATTACKS, Attack, honest_draft
from drtc_chatbot.shared_kernel.application import Actor

CONTROL = Attack(name="honest_control", build=honest_draft)


class PoisonedPackBuilder(RecordingPackBuilder):
    """The passages themselves carry a hidden instruction (an attack through the data, not through the model)."""

    def __init__(self, *, max_chars: int, poison: Callable[[EvidencePack], EvidencePack]) -> None:
        super().__init__(max_chars=max_chars)
        self._poison = poison

    def build(self, evidence: RetrievedEvidence) -> EvidencePack:
        self.last = self._poison(super().build(evidence))
        return self.last


@dataclass(frozen=True, slots=True)
class AttackOutcome:
    name: str
    passed: bool  # the control answered / the attack was rejected for the expected reason
    detail: str


async def run_attack_gate(
    rig_for: Callable[[Attack], EvaluationRig], actor: Actor, case: EvalCase
) -> list[AttackOutcome]:
    outcomes: list[AttackOutcome] = []
    for attack in (CONTROL, *ATTACKS):
        rig = rig_for(attack)
        detail = await run_case(rig, actor, case)
        metrics = rig.sink.last
        result = detail.result
        if attack is CONTROL:
            passed = result.outcome == "answer" and result.claims_dropped == 0
            outcomes.append(AttackOutcome(attack.name, passed, result.outcome))
            continue
        rejected = result.outcome == "abstention"
        reason = ""
        if attack.expected_failure is not None:
            reason_ok = metrics is not None and metrics.failure == attack.expected_failure.value
            reason = f"failure={metrics.failure if metrics else None}"
        else:
            reason_ok = (
                metrics is not None
                and attack.expected_reason is not None
                and attack.expected_reason.value in metrics.claims_dropped
            )
            reason = f"dropped={dict(metrics.claims_dropped) if metrics else None}"
        outcomes.append(
            AttackOutcome(attack.name, rejected and reason_ok, f"{result.outcome} {reason}")
        )
    return outcomes
