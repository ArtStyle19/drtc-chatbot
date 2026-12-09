"""AnswersEvaluationStore adapter: baseline, reports and the changelog under ``evaluation/``.

The reviewer's sheet (``.md``) is for the legal reviewer: for each question, what was asked, what the golden set
expects, what the assistant answered with the words of the norm next to each claim, and the passages it rests on.
"""

import json
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from drtc_chatbot.contexts.consultation.application.report import AnswersReport, CaseDetail
from drtc_chatbot.shared_kernel.domain import InvariantViolationError

CHANGELOG_HEADER = """# Registro de cambios de la línea base de evaluación

Cada vez que cambia `baseline.json` se agrega aquí una entrada con la fecha, el motivo y las cifras
nuevas (lo hace `drtc-retrieval eval --write-baseline --reason "…"`). La compuerta de CI compara contra
esa línea base: empeorar más que la tolerancia falla; cambiar la línea base exige dejar esta constancia.

"""
_PERCENT = {
    "validated_rate": "validadas",
    "false_abstention_rate": "falsa abstención",
    "correct_abstention_rate": "abstención correcta",
    "dropped_claim_rate": "afirmaciones descartadas",
    "citation_precision": "precisión de citas",
    "citation_coverage": "cobertura de citas",
    "support_in_context": "soporte en contexto",
    "behaviour_pass_rate": "comportamiento",
}
_PASSAGE_CHARS = 1_500


def _pct(value: Any) -> str:
    return "—" if value is None else f"{value * 100:.0f} %"


class AnswersReportFiles:
    def __init__(self, evaluation_dir: Path) -> None:
        self._baseline = evaluation_dir / "answers-baseline.json"
        self._changelog = evaluation_dir / "CHANGELOG.md"
        self._reports = evaluation_dir / "reports"

    # ------------------------------------------------------------------------------------- baseline
    def read_baseline(self) -> Mapping[str, Any]:
        try:
            return dict(json.loads(self._baseline.read_text(encoding="utf-8")))
        except FileNotFoundError as error:
            raise InvariantViolationError(
                "No hay línea base de respuestas: ejecute `drtc-consult eval --write-baseline --reason …`."
            ) from error

    def write_baseline(
        self, metrics: Mapping[str, Any], *, reason: str, meta: Mapping[str, Any]
    ) -> None:
        if not reason.strip():
            raise InvariantViolationError(
                "Cambiar la línea base de respuestas exige un motivo (--reason)."
            )
        content = {**meta, "metrics": dict(metrics)}
        self._baseline.write_text(
            json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        text = (
            self._changelog.read_text(encoding="utf-8")
            if self._changelog.exists()
            else CHANGELOG_HEADER
        )
        numbers = ", ".join(
            f"{label} {_pct(metrics.get(key))}"
            for key, label in _PERCENT.items()
            if metrics.get(key) is not None
        )
        entry = [
            f"## {meta['recorded_on']}",
            "",
            reason.strip(),
            "",
            f"- **respuestas** ({meta.get('generator')}, {meta.get('retrieval')}): {numbers}",
        ]
        self._changelog.write_text(
            text.rstrip("\n") + "\n\n" + "\n".join(entry) + "\n", encoding="utf-8"
        )

    # --------------------------------------------------------------------------------------- report
    def write_report(self, report: AnswersReport) -> tuple[Path, Path]:
        self._reports.mkdir(parents=True, exist_ok=True)
        stem = f"{report.generated_at[:10]}-answers-{report.generator.replace('/', '_')}-{report.dataset}"
        json_path, md_path = self._reports / f"{stem}.json", self._reports / f"{stem}.md"
        json_path.write_text(
            json.dumps(self._payload(report), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        md_path.write_text(self._sheet(report), encoding="utf-8")
        return json_path, md_path

    @staticmethod
    def _payload(report: AnswersReport) -> dict[str, Any]:
        return {
            "generated_at": report.generated_at,
            "dataset": report.dataset,
            "generator": report.generator,
            "retrieval": report.retrieval,
            "approved_questions": report.approved_questions,
            "stopped_because": report.stopped_because,
            "not_run": report.not_run,
            "metrics": report.metrics,
            "metrics_approved": report.metrics_approved,
            "cases": [
                {"id": d.case.id, "review_status": d.case.review_status, **asdict(d.result)}
                for d in report.details
            ],
        }

    @staticmethod
    def _sheet(report: AnswersReport) -> str:
        out = [
            f"# Hoja del revisor · respuestas · {report.dataset}",
            "",
            f"> {report.draft_notice}",
            "",
            *(
                [
                    f"> **Corrida incompleta**: se detuvo (`{report.stopped_because}`); {report.not_run} sin enviar.",
                    "",
                ]
                if report.stopped_because
                else []
            ),
            f"- Generador: `{report.generator}` · recuperación: `{report.retrieval}` · {report.generated_at}",
            "",
            "## Cifras",
            "",
            "| Métrica | Todas | Aprobadas |",
            "|---|---|---|",
        ]
        for key, label in _PERCENT.items():
            out.append(
                f"| {label} | {_pct(report.metrics.get(key))} | {_pct(report.metrics_approved.get(key))} |"
            )
        out += ["", "## Preguntas", ""]
        for detail in report.details:
            out += AnswersReportFiles._case(detail)
        return "\n".join(out) + "\n"

    @staticmethod
    def _case(detail: CaseDetail) -> list[str]:
        case, result = detail.case, detail.result
        lines = [
            f"### {case.id} · {result.outcome}"
            + (f" ({result.abstention_reason})" if result.abstention_reason else "")
            + (f" · falla del proveedor: {result.failure}" if result.failure else ""),
            "",
            f"**Pregunta** ({case.review_status}): {case.question}",
            "",
        ]
        if case.expected:
            lines += [
                "**Se esperaba:** "
                + "; ".join(f"`{e.version_id}` `{e.path}`" for e in case.expected),
                "",
            ]
        for text in case.supporting_texts:
            lines += [f"> Texto de respaldo esperado: «{text}»", ""]
        if detail.answer_lines:
            lines += ["**Respuesta**", ""] + [f"- {line}" for line in detail.answer_lines] + [""]
        if result.drop_reasons:
            reasons = ", ".join(
                f"{name} × {count}" for name, count in sorted(result.drop_reasons.items())
            )
            lines += [f"Afirmaciones descartadas por el validador: {reasons}.", ""]
        if result.omitted_claims:
            lines += [
                f"Se omitieron {result.omitted_claims} afirmaciones que no se pudieron respaldar.",
                "",
            ]
        for citation, passage in detail.passages:
            shown = passage if len(passage) <= _PASSAGE_CHARS else passage[:_PASSAGE_CHARS] + " […]"
            lines += [f"<details><summary>{citation}</summary>", "", shown, "", "</details>", ""]
        lines += [
            "**Veredicto del revisor:** ☐ correcta · ☐ incompleta · ☐ incorrecta — Observaciones: ",
            "",
        ]
        return lines
