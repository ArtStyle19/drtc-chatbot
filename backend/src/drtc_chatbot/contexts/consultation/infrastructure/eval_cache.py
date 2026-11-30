"""Disk cache of the drafts a provider wrote, for EVALUATION runs only (``drtc-consult eval --cache``).

It exists so that a run that stops half way (the free tier of a provider runs out) can resume without paying twice
for the questions already answered. It lives under ``evaluation/.cache/`` (git-ignored) and is wired ONLY into the
command line: the web application never builds it, so no question or answer is ever stored by the service. The
cached questions are the golden-set test questions; the key is a hash, not the text.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from drtc_chatbot.contexts.consultation.application.dto import Generation, GenerationRequest
from drtc_chatbot.contexts.consultation.application.ports import AnswerGenerator
from drtc_chatbot.contexts.consultation.domain.answer import (
    Citation,
    Claim,
    ClaimKind,
    DraftAnswer,
    Outcome,
)
from drtc_chatbot.contexts.consultation.infrastructure.prompt import prompt_hash

_SECTIONS = ("conclusion", "legal_basis", "analysis", "exceptions_and_limits")


def draft_to_json(draft: DraftAnswer) -> dict[str, Any]:
    return {
        "outcome": draft.outcome.value,
        "missing_information": draft.missing_information,
        **{
            section: [
                {
                    "text": claim.text,
                    "kind": claim.kind.value,
                    "citations": [
                        {"evidence_id": c.evidence_id, "quote": c.quote} for c in claim.citations
                    ],
                }
                for claim in getattr(draft, section)
            ]
            for section in _SECTIONS
        },
    }


def draft_from_json(raw: dict[str, Any]) -> DraftAnswer:
    def claims(items: list[dict[str, Any]]) -> tuple[Claim, ...]:
        return tuple(
            Claim(
                item["text"],
                ClaimKind(item["kind"]),
                tuple(Citation(c["evidence_id"], c["quote"]) for c in item["citations"]),
            )
            for item in items
        )

    return DraftAnswer(
        outcome=Outcome(raw["outcome"]),
        missing_information=raw["missing_information"],
        **{section: claims(raw[section]) for section in _SECTIONS},
    )


class CachingAnswerGenerator:
    """Wraps a real generator: a question already answered with the same evidence, prompt and model is read back."""

    def __init__(self, inner: AnswerGenerator, directory: Path) -> None:
        self._inner = inner
        self._directory = directory
        self.hits = 0
        self.misses = 0

    # the generator's identity is the inner one's
    @property
    def provider(self) -> str:
        return self._inner.provider

    @property
    def model(self) -> str:
        return self._inner.model

    @property
    def external(self) -> bool:
        return self._inner.external

    @property
    def demo(self) -> bool:
        return self._inner.demo

    @property
    def data_notice(self) -> str | None:
        return self._inner.data_notice

    def _path(self, request: GenerationRequest) -> Path:
        key = "|".join(
            (self._inner.provider, self._inner.model, prompt_hash(), request.prompt_version,
             request.evidence.content_hash, request.question)
        )  # fmt: skip
        return self._directory / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    async def generate(self, request: GenerationRequest) -> Generation:
        path = self._path(request)
        if path.exists():
            self.hits += 1
            return Generation(
                draft_from_json(json.loads(path.read_text(encoding="utf-8"))),
                tokens_in=0,
                tokens_out=0,
                usage_estimated=False,
                latency_ms=0.0,
                prompt_hash=prompt_hash(),
            )
        self.misses += 1
        generation = await self._inner.generate(request)
        self._directory.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(draft_to_json(generation.draft), ensure_ascii=False), encoding="utf-8"
        )
        return generation
