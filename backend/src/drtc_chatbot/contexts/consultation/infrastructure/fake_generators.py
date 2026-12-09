"""Generators that need no network, no key and no money: the demo, the oracle and the adversary.

``ExtractiveAnswerGenerator`` lets the whole screen be tried offline (it says so: ``demo``); it only copies
sentences of the evidence, so it proves the pipeline and the validator, NOT the quality of a model. The oracle is
the honest upper bound the evaluation gate measures; the adversary replays the table of named attacks.
"""

import re
from collections.abc import Collection

from drtc_chatbot.contexts.consultation.application.dto import Generation, GenerationRequest
from drtc_chatbot.contexts.consultation.domain.answer import (
    Citation,
    Claim,
    ClaimKind,
    DraftAnswer,
    Outcome,
)
from drtc_chatbot.contexts.consultation.domain.evidence import EvidenceItem, EvidencePack
from drtc_chatbot.contexts.consultation.domain.quote import MIN_QUOTE_WORDS
from drtc_chatbot.contexts.consultation.infrastructure.attacks import Attack

_ABBREVIATIONS = frozenset(
    {"art", "lit", "num", "núm", "inc", "nro", "n", "d.s", "ss", "sr", "sra", "dr"}
)
_SENTENCE_END = re.compile(r"[.;:](?=\s+[A-ZÁÉÍÓÚÑ¿¡])")
# A sentence of a norm often ends with its condition: cut it as late as possible, and say so when cut.
_MAX_WORDS = 90
_CUT = " […]"
_QUOTE_WORDS = 12


def first_sentence(text: str) -> str:
    """The first sentence of a provision, not cut at ``art. 5`` or ``N.° 27181``."""
    flat = " ".join(text.split())
    for match in _SENTENCE_END.finditer(flat):
        before = flat[: match.start()].rsplit(" ", maxsplit=1)[-1].lower().rstrip(".")
        if before in _ABBREVIATIONS:
            continue
        flat = flat[: match.end()]
        break
    words = flat.split()
    return " ".join(words[:_MAX_WORDS]) + (_CUT if len(words) > _MAX_WORDS else "")


def quote_of(sentence: str) -> str:
    return " ".join(sentence.split()[:_QUOTE_WORDS])


def _claim(item: EvidenceItem) -> Claim | None:
    sentence = first_sentence(item.text)
    if len(sentence.split()) < MIN_QUOTE_WORDS:
        return None
    return Claim(sentence, ClaimKind.RULE, (Citation(item.id, quote_of(sentence)),))


def _draft(items: Collection[EvidenceItem], *, limit: int) -> DraftAnswer:
    claims = [claim for item in items if (claim := _claim(item)) is not None][:limit]
    if not claims:
        return DraftAnswer(outcome=Outcome.INSUFFICIENT_EVIDENCE)
    return DraftAnswer(outcome=Outcome.ANSWER, conclusion=claims[:1], legal_basis=claims)  # type: ignore[arg-type]


class _Fake:
    provider = "fake"
    external = False
    data_notice: str | None = None
    demo = False
    model = "fake"

    def _generation(self, draft: DraftAnswer) -> Generation:
        return Generation(draft, tokens_in=0, tokens_out=0, usage_estimated=True, latency_ms=0.0)


class ExtractiveAnswerGenerator(_Fake):
    """Demo: the conclusion and the legal basis are the first sentences of the first provisions, with their quote."""

    model = "extractive-demo"
    demo = True

    async def generate(self, request: GenerationRequest) -> Generation:
        return self._generation(_draft(request.evidence.items, limit=3))


class OracleAnswerGenerator(_Fake):
    """Answers only from the provisions the golden set expects: the best a perfect model could do here."""

    model = "oracle"

    def __init__(self, expected_paths: Collection[tuple[str, str]]) -> None:
        self._expected = set(expected_paths)  # (version_id, path)

    async def generate(self, request: GenerationRequest) -> Generation:
        if (
            not self._expected
        ):  # a question whose expected citation is a page, not a provision: use what was found
            return self._generation(_draft(request.evidence.items, limit=3))
        wanted = [
            item
            for item in request.evidence.items
            if any(
                item.version_id == version
                and (
                    item.path == path
                    or item.path.startswith(path + "/")
                    or path.startswith(item.path + "/")
                )
                for version, path in self._expected
            )
        ]
        return self._generation(_draft(wanted, limit=3))


class FixedOutcomeGenerator(_Fake):
    """The ideal answer to a question the norms do not cover: it says so (the oracle for unanswerable ones)."""

    model = "oracle-abstain"

    def __init__(self, outcome: Outcome = Outcome.OUT_OF_SCOPE) -> None:
        self._outcome = outcome

    async def generate(self, request: GenerationRequest) -> Generation:
        del request  # the answer does not depend on what was found
        return self._generation(DraftAnswer(outcome=self._outcome))


class AdversarialAnswerGenerator(_Fake):
    """Replays one named attack (an honest answer with a single defect, or a provider failure)."""

    model = "adversarial"

    def __init__(self, attack: Attack) -> None:
        self._attack = attack

    @property
    def attack(self) -> Attack:
        return self._attack

    async def generate(self, request: GenerationRequest) -> Generation:
        pack: EvidencePack = request.evidence
        return self._generation(self._attack.build(pack))
