"""Rewrites the REAL streams the browser tests replay (``frontend/e2e/fixtures/consultation-streams.json``).

The validator, the citations and the wire format are the real ones; only the generator is scripted per case.

    cd backend && uv run python -m tests.support.capture_streams   # needs DRTC_TEST_DATABASE_URL
"""

import asyncio
import json
from dataclasses import replace

import httpx

from drtc_chatbot.bootstrap.container import ConsultationModule
from drtc_chatbot.contexts.consultation.application.dto import Generation, GenerationRequest
from drtc_chatbot.contexts.consultation.domain.answer import (
    Citation,
    Claim,
    ClaimKind,
    DraftAnswer,
    Outcome,
)
from drtc_chatbot.contexts.consultation.infrastructure.fake_analyzers import (
    AdversarialQueryAnalyzer,
    AnalyzerAttack,
    OracleQueryAnalyzer,
)
from drtc_chatbot.contexts.consultation.infrastructure.fake_generators import (
    ExtractiveAnswerGenerator,
)
from drtc_chatbot.contexts.retrieval.api import SearchMode
from drtc_chatbot.entrypoints.http.app import create_app
from tests.conftest import REPO_ROOT
from tests.support import consultation_stack as stack

OUTPUT = REPO_ROOT / "frontend" / "e2e" / "fixtures" / "consultation-streams.json"
QUESTION = "¿Cuándo se cancela la habilitación de un vehículo para el servicio de transporte?"
WITH_DNI = f"{QUESTION} DNI 45678912"  # a made-up number: the capture shows it hidden
# Spec 006: a follow-up of the first question, rewritten (or not) by an offline analyzer.
FOLLOW_UP = "¿Y se puede apelar esa decisión?"
REWRITE = "¿Se puede apelar la cancelación de la habilitación de un vehículo para el servicio de transporte?"
HISTORY = [
    {
        "question": QUESTION,
        "conclusion": "La habilitación vehicular se cancela en los supuestos que establece la norma.",
    }
]


class Scripted:
    provider, model, external, demo, data_notice = "fake", "fake", False, False, None

    def __init__(self, draft: DraftAnswer | None = None, error: Exception | None = None) -> None:
        self._draft, self._error = draft, error

    async def generate(self, request: GenerationRequest) -> Generation:
        if self._error is not None:
            raise self._error
        assert self._draft is not None
        return Generation(self._draft, 0, 0, usage_estimated=True, latency_ms=0.0)


class Partial(ExtractiveAnswerGenerator):
    """The demo answer plus ONE claim the validator must drop (a figure that is in no passage)."""

    async def generate(self, request: GenerationRequest) -> Generation:
        generation = await super().generate(request)
        item = request.evidence.items[0]
        bad = Claim(
            "El plazo es de 9999 días.",
            ClaimKind.RULE,
            (Citation(item.id, " ".join(item.text.split()[:8])),),
        )
        return replace(generation, draft=replace(generation.draft, analysis=(bad,)))


async def capture(url: str) -> None:
    await stack.load_corpus(url)
    # No meaning provider: the lexical cases do not need one and the hybrid case is then "degraded".
    app = create_app(stack.settings_for(url, embedding_provider="none"))
    container = app.state.container
    await stack.index(container, vectors=False)
    words = stack.evidence(container, SearchMode.LEXICAL)
    meaning = stack.evidence(container, SearchMode.HYBRID)
    unsupported = DraftAnswer(
        Outcome.ANSWER,
        conclusion=(Claim("Se cancela siempre.", ClaimKind.RULE, (Citation("E99", None),)),),
    )
    cases: dict[str, tuple] = {  # type: ignore[type-arg]
        "answer": (words, ExtractiveAnswerGenerator(), WITH_DNI),
        "partial": (words, Partial(), QUESTION),
        "outOfScope": (words, Scripted(DraftAnswer(Outcome.OUT_OF_SCOPE)), QUESTION),
        "outOfScopeWithDni": (words, Scripted(DraftAnswer(Outcome.OUT_OF_SCOPE)), WITH_DNI),
        "insufficientEvidence": (
            words,
            Scripted(
                DraftAnswer(
                    Outcome.INSUFFICIENT_EVIDENCE,
                    missing_information="El tipo de vehículo y la modalidad del servicio",
                )
            ),
            QUESTION,
        ),
        "unsupportedClaims": (words, Scripted(unsupported), QUESTION),
        "searchDegraded": (meaning, ExtractiveAnswerGenerator(), QUESTION),
        "providerFailed": (words, None, QUESTION),
        "error": (words, Scripted(error=RuntimeError("scripted failure")), QUESTION),
        "followUp": (
            words,
            ExtractiveAnswerGenerator(),
            FOLLOW_UP,
            OracleQueryAnalyzer(REWRITE),
        ),
        "followUpCombined": (
            words,
            ExtractiveAnswerGenerator(),
            FOLLOW_UP,
            AdversarialQueryAnalyzer(AnalyzerAttack.INVENTS_ARTICLE),
        ),
    }
    streams: dict[str, str] = {}
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://capture") as client:
        for name, (retriever, generator, question, *analyzer) in cases.items():
            app.state.consultation = ConsultationModule(
                ask_question=stack.consultation(retriever, generator, *analyzer)
            )
            body: dict[str, object] = {"question": question}
            if analyzer:
                body["history"] = HISTORY
            response = await client.post("/api/v1/consultations/stream", json=body)
            response.raise_for_status()
            streams[name] = response.text
    await container.aclose()
    OUTPUT.write_text(
        json.dumps(
            {
                "question": QUESTION,
                "followUp": {"question": FOLLOW_UP, "history": HISTORY},
                "streams": streams,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    for name, body in streams.items():
        last = json.loads([line for line in body.split("\n") if line.startswith("data: ")][-1][6:])
        reason = (last.get("abstention") or {}).get("reason", "")
        print(f"{name}: {last['type']} {reason}".rstrip())
    print(f"written: {OUTPUT}")


def main() -> None:
    url = stack.test_database_url()
    stack.migrate_and_empty(url)
    asyncio.run(capture(url))


if __name__ == "__main__":
    main()
