"""``drtc-consult``: what it shows, and that nothing leaves the server without a yes."""

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from drtc_chatbot.contexts.consultation.application.report import AnswersReport
from drtc_chatbot.contexts.consultation.application.run_answer_evaluation import RunAnswerEvaluation
from drtc_chatbot.contexts.consultation.domain.errors import GenerationFailure
from drtc_chatbot.contexts.consultation.domain.evaluation import EvalCase
from drtc_chatbot.contexts.consultation.presentation.cli.app import build_app
from drtc_chatbot.shared_kernel.domain import InvariantViolationError
from tests.unit.consultation.test_run_answer_evaluation import (
    ANSWERABLE,
    ANSWERABLE_AGAIN,
    UNANSWERABLE,
    Source,
    failing_rigs,
    rigs,
)

runner = CliRunner()
ANSWERABLE_THIRD = EvalCase("q-8", "¿Cuándo se cancela otra vez?", "golden", "draft", True)


@dataclass
class Info:
    provider: str = "gemini"
    model: str = "gemini-3.8-flash"
    external: bool = True
    data_notice: str | None = "Google puede usar y revisar lo que se envíe."
    worst_case_cost_usd: float | None = 0.02


@dataclass
class Outcome:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class Session:
    ask: Any
    info: Info | None


class Store:
    def __init__(self) -> None:
        self.baseline: Mapping[str, Any] | None = None
        self.reasons: list[str] = []
        self.reports: list[AnswersReport] = []

    def read_baseline(self) -> Mapping[str, Any]:
        if self.baseline is None:
            raise InvariantViolationError("No hay línea base de respuestas")
        return self.baseline

    def write_baseline(
        self, metrics: Mapping[str, Any], *, reason: str, meta: Mapping[str, Any]
    ) -> None:
        self.baseline = {**meta, "metrics": dict(metrics)}
        self.reasons.append(reason)

    def write_report(self, report: AnswersReport) -> tuple[Path, Path]:
        self.reports.append(report)
        return Path("r.json"), Path("r.md")


class Clock:
    def now(self) -> datetime:
        return datetime(2026, 11, 30, 12, tzinfo=UTC)


@dataclass
class Search:
    tokens: int
    model: str = "gemini-embedding-2"
    data_notice: str | None = "Google puede usar y revisar lo que se envíe."
    cost_usd: float | None = 0.0001


class Module:
    def __init__(
        self, *, external: bool = False, attacks_pass: bool = True, external_search: bool = False
    ) -> None:
        self.external_search, self.sent_for_search = external_search, 0
        self.source = Source([ANSWERABLE, UNANSWERABLE])
        self.datasets, self.store, self.clock = self.source, Store(), Clock()
        self._external, self._attacks_pass, self.evaluations = external, attacks_pass, 0

    def evaluation(
        self, generator: str, retrieval: str, *, cache: bool = False
    ) -> RunAnswerEvaluation:
        self.evaluations += 1
        return RunAnswerEvaluation(
            self.source, rigs, now=lambda: datetime(2026, 11, 30, tzinfo=UTC)
        )

    def describe(self, generator: str, /) -> Info | None:
        return (
            Info()
            if self._external and generator == "real"
            else (
                None
                if generator == "real"
                else Info(external=False, data_notice=None, worst_case_cost_usd=0.0)
            )
        )

    async def attack_gate(self, retrieval: str, actor: Any, case: Any, /) -> list[Outcome]:
        return [
            Outcome("honest_control", True, "answer"),
            Outcome("invented_id", self._attacks_pass, "x"),
        ]

    async def analyzer_attacks(self) -> list[Outcome]:
        return [Outcome("follow_up_honest_control", True, "reformulated")]

    def search_send(self, questions: Any, /) -> Search | None:
        if not self.external_search:
            return None
        self.sent_for_search = len(questions)
        return Search(tokens=len(questions) * 20)

    def ask(self, provider: str, /) -> Any:
        if provider == "none":
            return None
        external = provider != "fake"
        return Session(rigs(ANSWERABLE).ask, Info(provider=provider) if external else None)


def app_for(module: Module):  # type: ignore[no-untyped-def]
    @asynccontextmanager
    async def factory() -> AsyncIterator[Module]:
        yield module

    return build_app(factory)  # type: ignore[arg-type]


@pytest.mark.spec("005-FR-039")
def test_eval_prints_the_metrics_and_says_the_questions_are_drafts() -> None:
    result = runner.invoke(app_for(Module()), ["eval"])

    assert result.exit_code == 0, result.output
    assert "golden-v1 · generador oracle · recuperación lexical" in result.output
    assert "borrador" in result.output and "abstención correcta: 100 %" in result.output


@pytest.mark.spec("005-FR-043")
def test_the_report_and_the_reviewers_sheet_are_written_only_when_asked() -> None:
    module = Module()

    runner.invoke(app_for(module), ["eval"])
    assert module.store.reports == []
    result = runner.invoke(app_for(module), ["eval", "--report"])

    assert len(module.store.reports) == 1 and "hoja del revisor r.md" in result.output


@pytest.mark.spec("005-FR-041")
def test_a_baseline_cannot_be_written_without_a_reason() -> None:
    result = runner.invoke(app_for(Module()), ["eval", "--write-baseline"])

    assert result.exit_code == 2 and "--reason" in result.output


@pytest.mark.spec("005-FR-041")
def test_the_baseline_is_written_checked_and_a_worse_run_fails() -> None:
    module = Module()
    runner.invoke(app_for(module), ["eval", "--write-baseline", "--reason", "Línea base inicial"])
    assert module.store.reasons == ["Línea base inicial"]

    same = runner.invoke(app_for(module), ["eval", "--check-baseline"])
    assert same.exit_code == 0 and "Sin empeoramientos" in same.output

    assert module.store.baseline is not None
    module.store.baseline = {
        "metrics": {
            **module.store.baseline["metrics"],
            "citation_precision": 1.0,
            "validated_rate": 1.5,
        }
    }
    worse = runner.invoke(app_for(module), ["eval", "--check-baseline"])
    assert (
        worse.exit_code == 1
        and "EMPEORÓ" in worse.output
        and "preguntas con respuesta que se respondieron" in worse.output
    )


@pytest.mark.spec("005-FR-042")
def test_a_real_run_shows_the_estimate_and_the_data_notice_and_without_a_yes_sends_nothing() -> (
    None
):
    module = Module(external=True)

    result = runner.invoke(
        app_for(module), ["eval", "--generator", "real", "--retrieval", "hybrid"]
    )

    assert result.exit_code == 2  # no terminal, no --yes
    assert "Google puede usar y revisar" in result.output
    assert (
        "Se enviarán 2 preguntas a gemini/gemini-3.8-flash" in result.output
        and "0.04 USD" in result.output
    )
    assert "Nada se envió" in result.output
    assert module.store.reports == []


@pytest.mark.spec("005-FR-042")
def test_with_an_explicit_yes_the_real_run_proceeds() -> None:
    result = runner.invoke(app_for(Module(external=True)), ["eval", "--generator", "real", "--yes"])

    assert result.exit_code == 0 and "Se enviarán 2 preguntas" in result.output


def test_a_real_run_without_a_configured_provider_is_an_error_not_a_silent_fallback() -> None:
    result = runner.invoke(app_for(Module(external=False)), ["eval", "--generator", "real"])

    assert result.exit_code == 1 and "no está configurado" in result.output


@pytest.mark.spec("005-FR-040")
def test_the_attack_gate_lists_every_check_and_fails_when_one_gets_through() -> None:
    ok = runner.invoke(app_for(Module()), ["eval", "--generator", "adversarial"])
    bad = runner.invoke(app_for(Module(attacks_pass=False)), ["eval", "--generator", "adversarial"])

    assert (
        ok.exit_code == 0
        and "3 de 3 comprobaciones pasan" in ok.output  # the answers' and the follow-ups' checks
        and "✔ invented_id" in ok.output
    )
    assert bad.exit_code == 1 and "✘ invented_id" in bad.output


def test_unknown_options_are_refused_with_what_is_valid() -> None:
    assert (
        "--generator debe ser uno de"
        in runner.invoke(app_for(Module()), ["eval", "--generator", "magic"]).output
    )
    assert (
        "--retrieval debe ser uno de"
        in runner.invoke(app_for(Module()), ["eval", "--retrieval", "magic"]).output
    )


@pytest.mark.spec("005-FR-005")
def test_ask_shows_the_answer_with_its_quote_and_citation_and_can_print_json() -> None:
    plain = runner.invoke(app_for(Module()), ["ask", "¿Cuándo se cancela la habilitación?"])
    as_json = runner.invoke(
        app_for(Module()), ["ask", "¿Cuándo se cancela la habilitación?", "--json"]
    )

    assert (
        plain.exit_code == 0
        and "conclusion" in plain.output
        and "(ds-017-2009-mtc, articulo:70)" in plain.output
    )
    assert '"outcome": "answer"' in as_json.output and '"quote"' in as_json.output


def test_ask_refuses_an_invalid_question_without_repeating_it() -> None:
    result = runner.invoke(app_for(Module()), ["ask", "x" * 601])

    assert result.exit_code == 1 and "xxxx" not in result.output


@pytest.mark.spec("005-FR-042")
def test_ask_with_an_external_provider_shows_the_estimate_of_that_provider_and_sends_nothing_without_a_yes() -> (
    None
):
    module = Module()

    result = runner.invoke(app_for(module), ["ask", "¿Cuándo se cancela?", "--provider", "gemini"])

    assert (
        result.exit_code == 2 and "Se enviará 1 pregunta a gemini/gemini-3.8-flash" in result.output
    )
    assert "Google puede usar y revisar" in result.output and "Nada se envió" in result.output
    assert "conclusion" not in result.output  # no answer: nothing was asked of the provider
    with_yes = runner.invoke(
        app_for(module), ["ask", "¿Cuándo se cancela?", "--provider", "gemini", "--yes"]
    )
    assert with_yes.exit_code == 0 and "conclusion" in with_yes.output


def test_ask_without_a_generator_for_that_provider_says_so() -> None:
    result = runner.invoke(app_for(Module()), ["ask", "¿hola?", "--provider", "none"])

    assert result.exit_code == 1 and "no hay generador" in result.output


# --------------------------------------------------------------- searching by meaning sends the questions out too
@pytest.mark.spec("005-FR-042")
def test_an_evaluation_that_searches_by_meaning_asks_before_sending_even_with_an_offline_generator() -> (
    None
):
    module = Module(external_search=True)

    result = runner.invoke(app_for(module), ["eval", "--retrieval", "hybrid"])

    assert result.exit_code == 2  # no terminal, no --yes
    assert (
        "Para buscar por significado se enviarán 2 preguntas a gemini-embedding-2" in result.output
    )
    assert "Google puede usar y revisar" in result.output
    assert "Nada se envió" in result.output
    assert "golden-v1 · generador" not in result.output  # nothing ran

    agreed = runner.invoke(app_for(module), ["eval", "--retrieval", "hybrid", "--yes"])
    assert agreed.exit_code == 0 and "golden-v1 · generador oracle" in agreed.output


@pytest.mark.spec("005-FR-042")
def test_searching_by_words_sends_nothing_and_asks_nothing() -> None:
    result = runner.invoke(
        app_for(Module(external_search=True)), ["eval", "--retrieval", "lexical"]
    )

    assert result.exit_code == 0
    assert "se enviarán" not in result.output.lower()


@pytest.mark.spec("005-FR-042")
def test_the_attacks_with_search_by_meaning_ask_before_sending_too() -> None:
    result = runner.invoke(
        app_for(Module(external_search=True)),
        ["eval", "--generator", "adversarial", "--retrieval", "hybrid"],
    )

    assert result.exit_code == 2 and "Nada se envió" in result.output
    assert "honest_control" not in result.output


@pytest.mark.spec("005-FR-042")
def test_ask_in_demo_mode_still_asks_when_the_search_would_send_the_question_out() -> None:
    module = Module(external_search=True)

    refused = runner.invoke(app_for(module), ["ask", "¿Cuándo se cancela?"])

    assert (
        refused.exit_code == 2
        and "Para buscar por significado se enviará 1 pregunta" in refused.output
    )
    assert "conclusion" not in refused.output

    agreed = runner.invoke(app_for(module), ["ask", "¿Cuándo se cancela?", "--yes"])
    assert agreed.exit_code == 0 and "conclusion" in agreed.output


@pytest.mark.spec("005-FR-042")
def test_one_confirmation_covers_the_search_and_the_writing_and_shows_both() -> None:
    result = runner.invoke(
        app_for(Module(external=True, external_search=True)),
        ["eval", "--generator", "real", "--retrieval", "hybrid"],
    )

    assert result.exit_code == 2
    assert "Para buscar por significado" in result.output
    assert "Se enviarán 2 preguntas a gemini/gemini-3.8-flash" in result.output
    assert result.output.count("Nada se envió") == 1


class RefusingModule(Module):
    """A provider whose quota is used up: every question is refused."""

    def evaluation(
        self, generator: str, retrieval: str, *, cache: bool = False
    ) -> RunAnswerEvaluation:
        self.source.cases = [ANSWERABLE, ANSWERABLE_AGAIN, ANSWERABLE_THIRD, UNANSWERABLE]
        return RunAnswerEvaluation(
            self.source,
            failing_rigs(GenerationFailure.QUOTA_EXHAUSTED, []),
            now=lambda: datetime(2026, 11, 30, tzinfo=UTC),
        )


@pytest.mark.spec("005-FR-042")
def test_a_real_run_that_is_being_refused_stops_says_so_and_exits_with_its_own_code() -> None:
    module = RefusingModule(external=True)

    result = runner.invoke(app_for(module), ["eval", "--generator", "real", "--yes", "--report"])

    assert result.exit_code == 3
    assert "Se detuvo tras 3 rechazos seguidos (quota_exhausted)" in result.output
    assert "quedaron 1 preguntas SIN enviar" in result.output
    assert module.store.reports[0].not_run == 1  # the report of what did run is still written
