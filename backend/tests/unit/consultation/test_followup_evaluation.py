"""The evaluation of follow-ups and its command (spec 006, FR-021-FR-023): offline, and nothing sent without a yes."""

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from drtc_chatbot.contexts.consultation.application.dto import RetrievedEvidence, RetrievedUnit
from drtc_chatbot.contexts.consultation.application.followup_evaluation import (
    EvaluateFollowUps,
    FollowUpCase,
    FollowUpReport,
    compare_follow_ups,
    summarize,
)
from drtc_chatbot.contexts.consultation.domain.errors import (
    GenerationFailure,
    GenerationUnavailableError,
)
from drtc_chatbot.contexts.consultation.infrastructure.fake_analyzers import OracleQueryAnalyzer
from drtc_chatbot.contexts.consultation.presentation.cli.app import build_app
from drtc_chatbot.shared_kernel.domain import InvariantViolationError
from tests.unit.consultation.fakes import ACTOR, SpyAnalyzer, retrieved_node
from tests.unit.consultation.test_consult_cli import Info, Module, Search

runner = CliRunner()
CASE = FollowUpCase(
    id="fu-01",
    turns=(("¿Es obligatorio el SOAT?", "Sí, es obligatorio."),),
    question="¿Y a quién cubre?",
    standalone="¿A quién cubre el SOAT en un accidente?",
    expected=(("ley-27181@2021", "articulo:30/numeral:30.2"),),  # the edition the fake nodes carry
    review_status="draft",
)


class Source:
    def __init__(self, cases: Sequence[FollowUpCase]) -> None:
        self.cases = list(cases)

    def load_follow_ups(self) -> Sequence[FollowUpCase]:
        return self.cases


class ScriptedSearch:
    """Finds article 30 only when the question names the SOAT and the accident together."""

    def __init__(self) -> None:
        self.received: list[str] = []

    async def retrieve(self, actor: Any, question: str, *, max_units: int) -> RetrievedEvidence:
        self.received.append(question)
        other = RetrievedUnit(
            "articulo:5", (retrieved_node("articulo:5", "x", instrument="ley-27181"),)
        )
        hit = RetrievedUnit(
            "articulo:30",
            (retrieved_node("articulo:30/numeral:30.2", "y", instrument="ley-27181"),),
        )
        units = (other, hit) if "SOAT" in question and "accidente" in question else (other,)
        return RetrievedEvidence(units, None, None)


def evaluation(analyzer: str, analyzer_for: Any = lambda case: None) -> EvaluateFollowUps:
    return EvaluateFollowUps(
        source=Source([CASE]),
        retriever=ScriptedSearch(),
        analyzer_for=analyzer_for,
        analyzer=analyzer,
        timeout_seconds=1.0,
        now=lambda: datetime(2026, 12, 4, tzinfo=UTC),
        give_up_after=2,
    )


@pytest.mark.spec("006-FR-022")
async def test_the_ideal_rewrite_finds_what_the_follow_up_alone_does_not() -> None:
    alone = await evaluation("none").execute(ACTOR, label="none", retrieval="lexical")
    ideal = await evaluation("oracle", lambda c: OracleQueryAnalyzer(c.standalone)).execute(
        ACTOR, label="oracle", retrieval="lexical"
    )

    assert alone.metrics["hit_at_10"] == 0.0
    assert ideal.metrics["hit_at_10"] == 1.0
    assert ideal.results[0].rank == 2 and ideal.metrics["mrr"] == 0.5
    assert ideal.results[0].mode == "reformulated"


@pytest.mark.spec("006-FR-022")
async def test_combined_searches_with_both_questions_and_says_why() -> None:
    report = await evaluation("combined").execute(ACTOR, label="combined", retrieval="lexical")

    assert report.results[0].used == "¿Y a quién cubre? ¿Es obligatorio el SOAT?"
    assert report.metrics["causes"] == {"not_configured": 1}


async def test_a_real_run_that_keeps_being_refused_stops_and_says_how_many_were_not_sent() -> None:
    refused = SpyAnalyzer(error=GenerationUnavailableError(GenerationFailure.QUOTA_EXHAUSTED))
    run = evaluation("real", lambda c: refused)
    run.source = Source([CASE] * 5)

    report = await run.execute(ACTOR, label="gemini/m", retrieval="lexical")

    assert report.stopped_because == "quota_exhausted"
    assert (len(report.results), report.not_run) == (2, 3)
    assert len(refused.received) == 2  # nothing more left the server


def test_the_summary_and_the_regression_check() -> None:
    assert summarize([])["hit_at_10"] is None
    worse = compare_follow_ups(
        {"hit_at_10": 0.5, "mrr": 0.40}, {"hit_at_10": 0.6875, "mrr": 0.41}, tolerance=0.02
    )

    assert [w.metric for w in worse] == ["hit_at_10"]


# ------------------------------------------------------------------------------------------------- the command
class Store:
    def __init__(self) -> None:
        self.baselines: dict[str, Mapping[str, Any]] = {}
        self.reports: list[FollowUpReport] = []

    def read_baseline(self, key: str, /) -> Mapping[str, Any]:
        if key not in self.baselines:
            raise InvariantViolationError("No hay línea base")
        return self.baselines[key]

    def write_baseline(self, key: str, report: FollowUpReport, /, *, reason: str) -> None:
        self.baselines[key] = dict(report.metrics)

    def write_report(self, report: FollowUpReport, /) -> tuple[Path, Path]:
        self.reports.append(report)
        return Path("f.json"), Path("f.md")


class FollowUpModule(Module):
    def __init__(self, *, analyzer_external: bool = False, external_search: bool = False) -> None:
        super().__init__(external_search=external_search)
        self.follow_up_store = Store()
        self._analyzer_external = analyzer_external
        self.ran: list[tuple[str, str]] = []

    def follow_ups(self, analyzer: str, retrieval: str, /) -> EvaluateFollowUps:
        self.ran.append((analyzer, retrieval))
        return evaluation(analyzer, lambda c: OracleQueryAnalyzer(c.standalone))

    def describe_analyzer(self) -> Info | None:
        return (
            Info(model="gemini-3.5-flash-lite", worst_case_cost_usd=0.003)
            if self._analyzer_external
            else None
        )


def app_for(module: FollowUpModule):  # type: ignore[no-untyped-def]
    @asynccontextmanager
    async def factory() -> AsyncIterator[FollowUpModule]:
        yield module

    return build_app(factory)  # type: ignore[arg-type]


@pytest.mark.spec("006-FR-022")
def test_the_offline_evaluation_prints_its_numbers_and_checks_the_baseline() -> None:
    module = FollowUpModule()
    app = app_for(module)

    written = runner.invoke(app, ["eval-followups", "--write-baseline", "--reason", "inicial"])
    checked = runner.invoke(app, ["eval-followups", "--check-baseline", "--report"])

    assert written.exit_code == 0, written.output
    assert "Seguimientos (oracle/lexical): acierto@10 100 %" in written.output
    assert checked.exit_code == 0 and "Sin empeoramientos" in checked.output
    assert len(module.follow_up_store.reports) == 1


@pytest.mark.spec("006-FR-022")
def test_a_real_run_shows_the_analyzer_and_its_cost_and_sends_nothing_without_a_yes() -> None:
    module = FollowUpModule(analyzer_external=True, external_search=True)

    result = runner.invoke(
        app_for(module), ["eval-followups", "--analyzer", "real", "--retrieval", "hybrid"]
    )

    assert result.exit_code == 2
    assert (
        "gemini/gemini-3.5-flash-lite" in result.output
        and "conversaciones de prueba" in result.output
    )
    assert "Para buscar por significado" in result.output and "Google puede usar" in result.output
    assert "Nada se envió" in result.output
    assert module.ran == [("real", "hybrid")]  # built, but its confirmation refused before any send


def test_a_real_run_without_an_external_analyzer_is_an_error() -> None:
    result = runner.invoke(app_for(FollowUpModule()), ["eval-followups", "--analyzer", "real"])

    assert result.exit_code == 1 and "DRTC_ANSWER_PROVIDER" in result.output


def test_an_unknown_analyzer_is_refused_with_what_is_valid() -> None:
    result = runner.invoke(app_for(FollowUpModule()), ["eval-followups", "--analyzer", "magic"])

    assert result.exit_code == 2 and "none, combined, oracle, real" in result.output


def test_searching_by_meaning_alone_also_asks_first() -> None:
    module = FollowUpModule(external_search=True)

    result = runner.invoke(app_for(module), ["eval-followups", "--retrieval", "hybrid"])

    assert result.exit_code == 2 and "Para buscar por significado" in result.output
    _ = Search  # the same shape the answers' command shows
