"""Where the evaluation of follow-ups keeps its baseline, its reports and its changelog entries (spec 006).

The baseline holds one entry per way of understanding and search (``oracle/lexical``, ``combined/lexical``…);
changing one needs a reason, written to ``evaluation/CHANGELOG.md`` like every other baseline.
"""

import json
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from drtc_chatbot.contexts.consultation.application.followup_evaluation import FollowUpReport
from drtc_chatbot.shared_kernel.domain import InvariantViolationError

_NOTICE = (
    "Las conversaciones de prueba están en BORRADOR: estas cifras miden el mecanismo, no la calidad "
    "jurídica, hasta que el revisor las apruebe."
)


def _pct(value: Any) -> str:
    return "—" if value is None else f"{float(value) * 100:.0f} %"


class FollowUpReportFiles:
    def __init__(self, evaluation_dir: Path) -> None:
        self._baseline = evaluation_dir / "follow-ups-baseline.json"
        self._changelog = evaluation_dir / "CHANGELOG.md"
        self._reports = evaluation_dir / "reports"

    def read_baseline(self, key: str) -> Mapping[str, Any]:
        try:
            entries = json.loads(self._baseline.read_text(encoding="utf-8"))["entries"]
        except FileNotFoundError as error:
            raise InvariantViolationError(
                "No hay línea base de seguimientos: ejecute `drtc-consult eval-followups "
                "--write-baseline --reason …`."
            ) from error
        if key not in entries:
            raise InvariantViolationError(f"La línea base de seguimientos no tiene «{key}».")
        return dict(entries[key]["metrics"])

    def write_baseline(self, key: str, report: FollowUpReport, *, reason: str) -> None:
        if not reason.strip():
            raise InvariantViolationError("Cambiar la línea base exige un motivo (--reason).")
        content: dict[str, Any] = (
            json.loads(self._baseline.read_text(encoding="utf-8"))
            if self._baseline.exists()
            else {"dataset": "follow-ups", "entries": {}}
        )
        content["entries"][key] = {
            "recorded_on": report.recorded_on,
            "metrics": dict(report.metrics),
        }
        self._baseline.write_text(
            json.dumps(content, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        metrics = report.metrics
        entry = [
            f"## {report.recorded_on}",
            "",
            reason.strip(),
            "",
            f"- **seguimientos** ({key}): acierto@10 {_pct(metrics.get('hit_at_10'))}, "
            f"MRR {metrics.get('mrr')}, conversaciones {metrics.get('conversations')}",
        ]
        text = self._changelog.read_text(encoding="utf-8")
        self._changelog.write_text(
            text.rstrip("\n") + "\n\n" + "\n".join(entry) + "\n", encoding="utf-8"
        )

    def write_report(self, report: FollowUpReport) -> tuple[Path, Path]:
        self._reports.mkdir(parents=True, exist_ok=True)
        stem = (
            f"{report.recorded_on}-followups-{report.analyzer.replace('/', '_')}-{report.retrieval}"
        )
        json_path, md_path = self._reports / f"{stem}.json", self._reports / f"{stem}.md"
        payload = {
            "recorded_on": report.recorded_on,
            "analyzer": report.analyzer,
            "retrieval": report.retrieval,
            "stopped_because": report.stopped_because,
            "not_run": report.not_run,
            "metrics": report.metrics,
            "cases": [asdict(r) for r in report.results],
        }
        json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        md_path.write_text(self._sheet(report), encoding="utf-8")
        return json_path, md_path

    @staticmethod
    def _sheet(report: FollowUpReport) -> str:
        m = report.metrics
        lines = [
            f"# Seguimientos · {report.analyzer} · {report.retrieval} · {report.recorded_on}",
            "",
            f"> {_NOTICE}",
            "",
            f"- Acierto@10: {_pct(m.get('hit_at_10'))} · MRR {m.get('mrr')} · "
            f"reformuladas {_pct(m.get('reformulated_rate'))} · combinadas {_pct(m.get('combined_rate'))}",
            f"- Demora de la reformulación: p50 {m.get('latency_p50_ms')} ms · p95 {m.get('latency_p95_ms')} ms",
            f"- Costo: {m.get('cost_usd')} USD ({m.get('tokens_in')} + {m.get('tokens_out')} tokens)",
            "",
            "| Conversación | Cómo se entendió | Causa | Posición | Pregunta buscada |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {r.id} | {r.mode} | {r.cause or '—'} | {r.rank or 'no está entre las 10'} | "
            f"{r.used.replace('|', '/')} |"
            for r in report.results
        ]
        return "\n".join(lines) + "\n"
