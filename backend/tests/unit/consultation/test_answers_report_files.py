"""Baseline, report and reviewer's sheet files of the answer evaluation."""

import json
from pathlib import Path

import pytest

from drtc_chatbot.contexts.consultation.application.report import AnswersReport, CaseDetail
from drtc_chatbot.contexts.consultation.domain.evaluation import (
    CaseResult,
    CitedProvision,
    EvalCase,
    ExpectedProvision,
)
from drtc_chatbot.contexts.consultation.infrastructure.answers_report_files import (
    AnswersReportFiles,
)
from drtc_chatbot.shared_kernel.domain import InvariantViolationError

META = {
    "recorded_on": "2026-11-30",
    "dataset": "golden-v1",
    "generator": "oracle",
    "retrieval": "lexical",
    "questions": 61,
}
METRICS = {
    "validated_rate": 1.0,
    "false_abstention_rate": 0.0,
    "citation_precision": 0.9,
    "support_in_context": None,
}


def report() -> AnswersReport:
    case = EvalCase(
        "q-001",
        "¿Cuándo se cancela la habilitación?",
        "golden",
        "draft",
        True,
        (ExpectedProvision("renat@2017", "articulo:70"),),
        ("se cancela por incumplimiento",),
    )
    result = CaseResult(
        "q-001",
        "answer",
        cited=(CitedProvision("renat@2017", "articulo:70", "articulo:70"),),
        claims_validated=2,
        supporting_found=1,
        supporting_total=1,
    )
    detail = CaseDetail(
        case,
        result,
        ("Conclusión: Se cancela. — «se cancela por incumplimiento» (RENAT, art. 70)",),
        (("RENAT, art. 70", "La habilitación se cancela por incumplimiento."),),
    )
    return AnswersReport(
        "2026-11-30T12:00:00+00:00", "golden-v1", "oracle", "lexical", METRICS, {}, 0, (detail,)
    )


@pytest.mark.spec("005-FR-041")
def test_a_baseline_is_written_with_its_metrics_and_leaves_a_changelog_entry(
    tmp_path: Path,
) -> None:
    files = AnswersReportFiles(tmp_path)

    files.write_baseline(METRICS, reason="Línea base inicial de respuestas", meta=META)

    saved = files.read_baseline()
    assert saved["metrics"]["validated_rate"] == 1.0 and saved["generator"] == "oracle"
    log = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## 2026-11-30" in log and "Línea base inicial de respuestas" in log
    assert (
        "**respuestas** (oracle, lexical): validadas 100 %, falsa abstención 0 %, precisión de citas 90 %"
        in log
    )
    assert (
        "soporte en contexto" not in log
    )  # a metric that was not measured is not reported as a figure


@pytest.mark.spec("005-FR-041")
def test_a_baseline_cannot_change_without_saying_why(tmp_path: Path) -> None:
    files = AnswersReportFiles(tmp_path)

    for reason in ("", "   "):
        with pytest.raises(InvariantViolationError, match="motivo"):
            files.write_baseline(METRICS, reason=reason, meta=META)
    assert not (tmp_path / "answers-baseline.json").exists()


def test_a_second_baseline_appends_to_the_changelog_and_keeps_the_first_entry(
    tmp_path: Path,
) -> None:
    files = AnswersReportFiles(tmp_path)
    files.write_baseline(METRICS, reason="Primera", meta=META)
    files.write_baseline(METRICS, reason="Segunda", meta={**META, "recorded_on": "2026-12-01"})

    log = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert log.index("Primera") < log.index("Segunda") and log.count("## 20") == 2


def test_reading_a_baseline_that_does_not_exist_says_how_to_create_it(tmp_path: Path) -> None:
    with pytest.raises(InvariantViolationError, match="--write-baseline"):
        AnswersReportFiles(tmp_path).read_baseline()


@pytest.mark.spec("005-FR-043")
def test_the_report_comes_as_json_for_machines_and_a_sheet_for_the_legal_reviewer(
    tmp_path: Path,
) -> None:
    json_path, md_path = AnswersReportFiles(tmp_path).write_report(report())

    assert json_path.name == "2026-11-30-answers-oracle-golden-v1.json" and md_path.suffix == ".md"
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["cases"][0]["id"] == "q-001" and payload["cases"][0]["outcome"] == "answer"
    assert "question" not in json.dumps(
        payload["cases"][0]
    )  # the machine report carries ids and numbers
    sheet = md_path.read_text(encoding="utf-8")
    assert "Todas las preguntas siguen en borrador" in sheet
    assert "¿Cuándo se cancela la habilitación?" in sheet
    assert "«se cancela por incumplimiento» (RENAT, art. 70)" in sheet
    assert (
        "<summary>RENAT, art. 70</summary>" in sheet
        and "La habilitación se cancela por incumplimiento." in sheet
    )
    assert "Veredicto del revisor" in sheet and "`articulo:70`" in sheet
