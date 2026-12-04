"""``drtc-consult``: ask a question and evaluate the answers (spec 005; messages in Spanish).

Whatever sends text to an external provider shows an estimate and the provider's data notice first and needs an
explicit yes; without a terminal and without ``--yes`` nothing is sent (exit code 2).
"""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Protocol, TypeVar

import typer

from drtc_chatbot.contexts.consultation.application.ask_question import AskQuestion
from drtc_chatbot.contexts.consultation.application.dto import (
    AbstentionEvent,
    AnswerEvent,
    ConsultationResult,
    ErrorEvent,
)
from drtc_chatbot.contexts.consultation.application.followup_evaluation import (
    ANALYZERS,
    EvaluateFollowUps,
    FollowUpCase,
    FollowUpReport,
    compare_follow_ups,
)
from drtc_chatbot.contexts.consultation.application.ports import (
    AnswersEvaluationStore,
    GoldenCaseSource,
)
from drtc_chatbot.contexts.consultation.application.record_feedback import (
    FeedbackGroup,
    FeedbackReport,
)
from drtc_chatbot.contexts.consultation.application.report import AnswersReport
from drtc_chatbot.contexts.consultation.application.run_answer_evaluation import (
    ConfirmationDeclinedError,
    RunAnswerEvaluation,
)
from drtc_chatbot.contexts.consultation.domain.errors import QuestionInvalidError
from drtc_chatbot.contexts.consultation.domain.evaluation import (
    DEFAULT_TOLERANCE,
    EvalCase,
    compare_to_baseline,
)
from drtc_chatbot.shared_kernel.application import Actor, ActorKind, Clock
from drtc_chatbot.shared_kernel.domain import DomainError

T = TypeVar("T")
ACTOR = Actor("cli", ActorKind.SERVICE)
GENERATORS = ("oracle", "extractive", "adversarial", "real")
RETRIEVALS = ("lexical", "hybrid")
_SMALLEST_SHOWN = 0.0001  # a cost below this is not worth four zeros
_GIVE_UP_AFTER = 3  # real runs stop after this many refusals in a row: nothing more is sent
_STOPPED_EXIT_CODE = 3
_LABELS = {
    "validated_rate": "preguntas con respuesta que se respondieron",
    "false_abstention_rate": "falsa abstención",
    "correct_abstention_rate": "abstención correcta",
    "dropped_claim_rate": "afirmaciones descartadas",
    "citation_precision": "precisión de citas",
    "citation_coverage": "cobertura de citas",
    "support_in_context": "soporte en contexto",
    "behaviour_pass_rate": "casos de comportamiento",
}


class GeneratorInfo(Protocol):
    @property
    def provider(self) -> str: ...
    @property
    def model(self) -> str: ...
    @property
    def external(self) -> bool: ...
    @property
    def data_notice(self) -> str | None: ...
    @property
    def worst_case_cost_usd(self) -> float | None: ...


class AttackResult(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def passed(self) -> bool: ...
    @property
    def detail(self) -> str: ...


class SearchSend(Protocol):
    @property
    def model(self) -> str: ...
    @property
    def data_notice(self) -> str | None: ...
    @property
    def tokens(self) -> int: ...
    @property
    def cost_usd(self) -> float | None: ...


class AskSession(Protocol):
    @property
    def ask(self) -> AskQuestion: ...
    @property
    def info(self) -> GeneratorInfo | None: ...


class FollowUpStore(Protocol):
    def read_baseline(self, key: str, /) -> Mapping[str, Any]: ...
    def write_baseline(self, key: str, report: FollowUpReport, /, *, reason: str) -> None: ...
    def write_report(self, report: FollowUpReport, /) -> tuple[Path, Path]: ...


class ConsultationCliModule(Protocol):
    @property
    def datasets(self) -> GoldenCaseSource: ...
    @property
    def store(self) -> AnswersEvaluationStore: ...
    @property
    def clock(self) -> Clock: ...
    def evaluation(
        self, generator: str, retrieval: str, *, cache: bool = False
    ) -> RunAnswerEvaluation: ...
    def search_send(self, questions: Sequence[str], /) -> SearchSend | None: ...
    def describe(self, generator: str, /) -> GeneratorInfo | None: ...
    def attack_gate(
        self, retrieval: str, actor: Actor, case: EvalCase, /
    ) -> Awaitable[Sequence[AttackResult]]: ...
    def ask(self, provider: str, /) -> AskSession | None: ...
    def follow_ups(self, analyzer: str, retrieval: str, /) -> EvaluateFollowUps: ...
    @property
    def follow_up_store(self) -> FollowUpStore: ...
    def describe_analyzer(self) -> GeneratorInfo | None: ...
    def analyzer_attacks(self) -> Awaitable[Sequence[AttackResult]]: ...
    @property
    def feedback_report(self) -> FeedbackReport: ...


ModuleFactory = Callable[[], AbstractAsyncContextManager[ConsultationCliModule]]


def _confirm_sending(*, yes: bool, what: str) -> None:
    """Nothing leaves the server without a visible estimate and an explicit yes (FR-042)."""
    if yes:
        return
    if sys.stdin.isatty():
        if typer.confirm(f"{what} ¿Continuar?", default=False):
            return
        raise typer.Exit(1)
    typer.secho(
        "Nada se envió. Para continuar sin preguntar, repita con --yes.",
        fg=typer.colors.YELLOW,
        err=True,
    )
    raise typer.Exit(2)


def _sending(questions: int) -> str:
    return "se enviará 1 pregunta" if questions == 1 else f"se enviarán {questions} preguntas"


def _small_money(value: float | None) -> str:
    if value is None:
        return "precio desconocido"
    return "menos de 0.0001 USD" if value < _SMALLEST_SHOWN else f"≈ {value:.4f} USD"


def _confirm_what_leaves(
    questions: int,
    *,
    search: SearchSend | None,
    generator: GeneratorInfo | None,
    yes: bool,
) -> None:
    """Shows EVERY send of this run (searching by meaning and writing the answer), then asks once (FR-042)."""
    drafting = generator is not None and generator.external
    if search is None and not drafting:
        return
    if search is not None:
        if search.data_notice:
            typer.secho(f"Aviso: {search.data_notice}", fg=typer.colors.YELLOW)
        typer.echo(
            f"Para buscar por significado {_sending(questions)} a {search.model}: "
            f"≈ {search.tokens:,} tokens, costo {_small_money(search.cost_usd)} (cota superior)."
        )
    if generator is not None and drafting:
        if generator.data_notice and generator.data_notice != (search and search.data_notice):
            typer.secho(f"Aviso: {generator.data_notice}", fg=typer.colors.YELLOW)
        worst = generator.worst_case_cost_usd
        cost = "precio desconocido" if worst is None else f"hasta ≈ {worst * questions:.2f} USD"
        typer.echo(
            f"{_sending(questions).capitalize()} a {generator.provider}/{generator.model}: "
            f"costo máximo estimado {cost} (cota superior)."
        )
    what = "y de las normas " if drafting else ""
    _confirm_sending(yes=yes, what=f"Los textos de las preguntas {what}salen del servidor.")


def _pct(value: float | int | None) -> str:
    return "—" if value is None else f"{float(value) * 100:.0f} %"


def _print_metrics(report: AnswersReport) -> None:
    typer.echo(f"{report.dataset} · generador {report.generator} · recuperación {report.retrieval}")
    typer.echo(f"  {report.draft_notice}")
    m = report.metrics
    typer.echo(
        f"  preguntas {m['questions']} ({m['answerable']} con respuesta) · casos de comportamiento {m['behaviour_cases']}"
    )
    for key, label in _LABELS.items():
        typer.echo(f"  {label}: {_pct(m.get(key))}")
    if m["tokens_in"] or m["tokens_out"]:
        typer.echo(
            f"  tokens {m['tokens_in']:,} + {m['tokens_out']:,} · costo ≈ {m['cost_usd']:.4f} USD"
        )


def _render_result(result: ConsultationResult) -> None:
    if result.answer:
        for section, claims in result.answer.sections.items():
            typer.secho(section.value, bold=True)
            for claim in claims:
                typer.echo(f"  - {claim.text}")
                for c in claim.citations:
                    cited = next((s.citation for s in result.sources if s.id == c.evidence_id), "")
                    typer.echo(f"      {f'«{c.quote}» ' if c.quote else ''}({cited})")
        typer.echo(f"\n{result.answer.validity_statement}\n{result.answer.disclaimer}")
        if result.answer.omitted_claims:
            typer.echo(
                f"Se omitieron {result.answer.omitted_claims} afirmaciones que no se pudieron respaldar."
            )
    elif result.abstention:
        typer.secho(
            f"Sin respuesta ({result.abstention.reason.value}): {result.abstention.message}",
            fg=typer.colors.YELLOW,
        )
        for source in result.sources:
            typer.echo(f"  relacionada: {source.citation}")
    if result.generator.demo:
        typer.secho(
            "Modo demostración: respuesta armada con frases de las normas, sin IA.",
            fg=typer.colors.CYAN,
        )


def _result_json(result: ConsultationResult) -> str:
    return json.dumps(
        {
            "outcome": result.outcome,
            "redactions": [{"kind": r.kind.value, "count": r.count} for r in result.redactions],
            "sources": [{"id": s.id, "citation": s.citation, "role": s.role.value} for s in result.sources],
            "answer": None if not result.answer else {
                section.value: [{"text": c.text, "citations": [{"source_id": x.evidence_id, "quote": x.quote} for x in c.citations]} for c in claims]
                for section, claims in result.answer.sections.items()
            },
            "abstention": None if not result.abstention else {"reason": result.abstention.reason.value, "message": result.abstention.message},
        },
        ensure_ascii=False,
        indent=2,
    )  # fmt: skip


def build_app(module_factory: ModuleFactory) -> typer.Typer:
    app = typer.Typer(
        help="Preguntas con respuesta citada y su evaluación (spec 005).",
        no_args_is_help=True,
        add_completion=False,
    )

    def run(action: Callable[[ConsultationCliModule], Awaitable[T]]) -> T:
        async def main() -> T:
            async with module_factory() as module:
                return await action(module)

        try:
            return asyncio.run(main())
        except typer.Exit:
            raise  # click's Exit is a RuntimeError: do not turn a deliberate exit code into an error
        except DomainError as error:
            typer.secho(f"Error: {error.message}", fg=typer.colors.RED, err=True)
            raise typer.Exit(1) from None
        except RuntimeError as error:
            typer.secho(f"Error: {error}", fg=typer.colors.RED, err=True)
            raise typer.Exit(1) from None

    @app.command("ask")
    def ask_cmd(
        question: Annotated[str, typer.Argument(help="La pregunta (hasta 600 caracteres).")],
        provider: Annotated[
            str, typer.Option(help="fake (demostración, sin IA), openai o gemini.")
        ] = "fake",
        as_json: Annotated[bool, typer.Option("--json", help="Salida en JSON.")] = False,
        yes: Annotated[
            bool, typer.Option("--yes", help="Confirma el envío al proveedor externo.")
        ] = False,
    ) -> None:
        """Hace una pregunta y muestra la respuesta validada o la abstención."""

        async def action(module: ConsultationCliModule) -> int:
            session = module.ask(provider)
            if session is None:
                typer.secho(
                    "Error: no hay generador configurado para ese proveedor.",
                    fg=typer.colors.RED,
                    err=True,
                )
                return 1
            _confirm_what_leaves(
                1, search=module.search_send([question]), generator=session.info, yes=yes
            )
            ask = session.ask
            terminal = None
            try:
                async for event in ask.execute(ACTOR, question):
                    if isinstance(event, AnswerEvent | AbstentionEvent | ErrorEvent):
                        terminal = event
            except QuestionInvalidError as error:
                typer.secho(f"Error: {error.message}", fg=typer.colors.RED, err=True)
                return 1
            if isinstance(terminal, ErrorEvent) or terminal is None:
                typer.secho("Error: la consulta falló.", fg=typer.colors.RED, err=True)
                return 1
            typer.echo(_result_json(terminal.result)) if as_json else _render_result(
                terminal.result
            )
            return 0

        code = run(action)
        if code:
            raise typer.Exit(code)

    @app.command("eval")
    def eval_cmd(
        dataset: Annotated[str, typer.Option(help="golden-v1 o answers-behaviour.")] = "golden-v1",
        generator: Annotated[
            str, typer.Option(help="oracle, extractive, adversarial o real.")
        ] = "oracle",
        retrieval: Annotated[str, typer.Option(help="lexical (sin red) o hybrid.")] = "lexical",
        limit: Annotated[int | None, typer.Option(help="Solo las primeras N preguntas.")] = None,
        cache: Annotated[
            bool,
            typer.Option("--cache", help="Reutiliza respuestas ya obtenidas (solo evaluación)."),
        ] = False,
        report: Annotated[
            bool, typer.Option("--report", help="Escribe el informe y la hoja del revisor.")
        ] = False,
        check_baseline: Annotated[
            bool,
            typer.Option(
                "--check-baseline", help="Falla si algo empeora respecto de la línea base."
            ),
        ] = False,
        write_baseline: Annotated[
            bool,
            typer.Option("--write-baseline", help="Fija estas cifras como la nueva línea base."),
        ] = False,
        reason: Annotated[
            str | None,
            typer.Option("--reason", help="Motivo del cambio de línea base (obligatorio)."),
        ] = None,
        tolerance: Annotated[
            float, typer.Option(help="Caída permitida antes de fallar.")
        ] = DEFAULT_TOLERANCE,
        pause: Annotated[
            float,
            typer.Option(
                min=0, help="Segundos entre preguntas (el plan gratuito rechaza las ráfagas)."
            ),
        ] = 0.0,
        yes: Annotated[
            bool, typer.Option("--yes", help="Confirma el envío al proveedor externo.")
        ] = False,
    ) -> None:
        """Mide las respuestas con el golden set o con los casos de comportamiento."""
        if generator not in GENERATORS:
            raise typer.BadParameter(f"--generator debe ser uno de: {', '.join(GENERATORS)}.")
        if retrieval not in RETRIEVALS:
            raise typer.BadParameter(f"--retrieval debe ser uno de: {', '.join(RETRIEVALS)}.")
        if write_baseline and not (reason and reason.strip()):
            raise typer.BadParameter("--write-baseline exige --reason con el motivo del cambio.")

        async def action(module: ConsultationCliModule) -> int:
            if generator == "adversarial":
                return await _attacks(module, retrieval, yes=yes)
            info = module.describe(generator)
            if generator == "real" and info is None:
                typer.secho(
                    "Error: DRTC_ANSWER_PROVIDER no está configurado para una corrida real.",
                    fg=typer.colors.RED,
                    err=True,
                )
                return 1

            async def confirm(cases: Sequence[EvalCase]) -> bool:
                search = (
                    module.search_send([c.question for c in cases])
                    if retrieval == "hybrid"
                    else None
                )
                _confirm_what_leaves(len(cases), search=search, generator=info, yes=yes)
                return True

            try:
                label = (
                    f"{info.provider}/{info.model}" if generator == "real" and info else generator
                )
                result = await module.evaluation(generator, retrieval, cache=cache).execute(
                    ACTOR, dataset, generator=label, retrieval=retrieval,
                    real_model=generator == "real", limit=limit, confirm=confirm, pause_seconds=pause,
                    give_up_after=_GIVE_UP_AFTER if generator == "real" else None,
                )  # fmt: skip
            except ConfirmationDeclinedError:
                return 1
            _print_metrics(result)
            if result.stopped_because:
                typer.secho(
                    f"Se detuvo tras {_GIVE_UP_AFTER} rechazos seguidos ({result.stopped_because}): "
                    f"quedaron {result.not_run} preguntas SIN enviar.",
                    fg=typer.colors.RED,
                    err=True,
                )
            if report:
                json_path, md_path = module.store.write_report(result)
                typer.echo(f"Informe: {json_path} y la hoja del revisor {md_path}")
            if write_baseline:
                today = module.clock.now().date().isoformat()
                meta = {
                    "recorded_on": today,
                    "dataset": dataset,
                    "generator": generator,
                    "retrieval": retrieval,
                    "questions": result.metrics["questions"],
                }
                module.store.write_baseline(result.metrics, reason=reason or "", meta=meta)
                typer.secho(
                    "Línea base de respuestas escrita y registrada en CHANGELOG.md.",
                    fg=typer.colors.GREEN,
                )
            if check_baseline:
                baseline = module.store.read_baseline()
                worse = compare_to_baseline(
                    result.metrics, baseline["metrics"], tolerance=tolerance
                )
                if worse:
                    typer.secho("EMPEORÓ respecto de la línea base:", fg=typer.colors.RED, err=True)
                    for r in worse:
                        typer.echo(
                            f"  - {_LABELS.get(r.metric, r.metric)}: {_pct(r.baseline)} → {_pct(r.current)}",
                            err=True,
                        )
                    return 1
                typer.secho("Sin empeoramientos respecto de la línea base.", fg=typer.colors.GREEN)
            return _STOPPED_EXIT_CODE if result.stopped_because else 0

        code = run(action)
        if code:
            raise typer.Exit(code)

    async def _attacks(module: ConsultationCliModule, retrieval: str, *, yes: bool) -> int:
        cases = [c for c in module.datasets.load("golden-v1") if c.answerable and c.expected]
        if retrieval == "hybrid":  # the same question for every attack: it is embedded once
            search = module.search_send([cases[0].question])
            _confirm_what_leaves(1, search=search, generator=None, yes=yes)
        outcomes = [
            *await module.attack_gate(retrieval, ACTOR, cases[0]),
            *await module.analyzer_attacks(),  # spec 006: rewrites of follow-ups
        ]
        failed = [o for o in outcomes if not o.passed]
        for outcome in outcomes:
            mark = "✔" if outcome.passed else "✘"
            typer.echo(f"  {mark} {outcome.name}: {outcome.detail}")
        typer.secho(
            f"{len(outcomes) - len(failed)} de {len(outcomes)} comprobaciones pasan (incluye el control honesto).",
            fg=typer.colors.GREEN if not failed else typer.colors.RED,
            err=bool(failed),
        )
        return 1 if failed else 0

    @app.command("feedback-report")
    def feedback_report_cmd(
        since: Annotated[
            str | None, typer.Option(help="Solo los votos desde esta fecha (AAAA-MM-DD).")
        ] = None,
    ) -> None:
        """Resume los votos 👍/👎 (spec 006): satisfacción y motivos, sin ningún texto."""
        try:
            start = datetime.fromisoformat(since).replace(tzinfo=UTC) if since else None
        except ValueError:
            raise typer.BadParameter("--since debe ser una fecha AAAA-MM-DD.") from None

        def line(name: str, group: FeedbackGroup) -> str:
            reasons = ", ".join(f"{k} {v}" for k, v in group.reasons.items()) or "—"
            return f"  {name}: {group.votes} votos, 👍 {_pct(group.satisfaction)} · motivos de 👎: {reasons}"

        async def action(module: ConsultationCliModule) -> int:
            summary = await module.feedback_report.execute(since=start)
            total = summary.total
            if total.votes == 0:
                typer.echo("Todavía no hay votos.")
                return 0
            typer.echo(
                f"Votos: {total.votes} · satisfacción (👍 / total) {_pct(total.satisfaction)} "
                "(meta del piloto: 80 %)"
            )
            for title, groups in (
                ("Por resultado", summary.by_outcome),
                ("Por proveedor y modelo", summary.by_model),
                ("Por tipo de pregunta", summary.by_follow_up),
            ):
                typer.echo(f"{title}:")
                for name, group in groups.items():
                    typer.echo(line(name, group))
            return 0

        code = run(action)
        if code:
            raise typer.Exit(code)

    @app.command("eval-followups")
    def eval_followups_cmd(
        analyzer: Annotated[
            str, typer.Option(help="none, combined, oracle (sin red) o real (el modelo rápido).")
        ] = "oracle",
        retrieval: Annotated[str, typer.Option(help="lexical (sin red) o hybrid.")] = "lexical",
        limit: Annotated[int | None, typer.Option(help="Solo las primeras N.")] = None,
        report: Annotated[bool, typer.Option("--report", help="Escribe el informe.")] = False,
        check_baseline: Annotated[
            bool, typer.Option("--check-baseline", help="Falla si empeora.")
        ] = False,
        write_baseline: Annotated[
            bool, typer.Option("--write-baseline", help="Fija estas cifras como línea base.")
        ] = False,
        reason: Annotated[str | None, typer.Option("--reason", help="Motivo del cambio.")] = None,
        tolerance: Annotated[float, typer.Option(help="Caída permitida.")] = DEFAULT_TOLERANCE,
        yes: Annotated[
            bool, typer.Option("--yes", help="Confirma el envío al proveedor externo.")
        ] = False,
    ) -> None:
        """Mide si la búsqueda encuentra lo que pide una pregunta de seguimiento (spec 006)."""
        if analyzer not in ANALYZERS:
            raise typer.BadParameter(f"--analyzer debe ser uno de: {', '.join(ANALYZERS)}.")
        if retrieval not in RETRIEVALS:
            raise typer.BadParameter(f"--retrieval debe ser uno de: {', '.join(RETRIEVALS)}.")
        if write_baseline and not (reason and reason.strip()):
            raise typer.BadParameter("--write-baseline exige --reason con el motivo del cambio.")

        async def action(module: ConsultationCliModule) -> int:
            info = module.describe_analyzer() if analyzer == "real" else None
            if analyzer == "real" and info is None:
                typer.secho(
                    "Error: DRTC_ANSWER_PROVIDER no tiene un analizador externo para una corrida real.",
                    fg=typer.colors.RED,
                    err=True,
                )
                return 1

            async def confirm(cases: Sequence[FollowUpCase]) -> bool:
                # What is searched is decided on the way; the follow-up plus the previous question bounds it.
                searched = [f"{c.question} {c.turns[-1][0]}" for c in cases]
                search = module.search_send(searched) if retrieval == "hybrid" else None
                if search is None and info is None:
                    return True
                if search is not None:
                    if search.data_notice:
                        typer.secho(f"Aviso: {search.data_notice}", fg=typer.colors.YELLOW)
                    typer.echo(
                        f"Para buscar por significado {_sending(len(cases))} a {search.model}: "
                        f"≈ {search.tokens:,} tokens, costo {_small_money(search.cost_usd)} (cota superior)."
                    )
                if info is not None:
                    if info.data_notice and info.data_notice != (search and search.data_notice):
                        typer.secho(f"Aviso: {info.data_notice}", fg=typer.colors.YELLOW)
                    worst = info.worst_case_cost_usd
                    cost = (
                        "precio desconocido"
                        if worst is None
                        else f"hasta ≈ {worst * len(cases):.4f} USD"
                    )
                    typer.echo(
                        f"Para reformular, {len(cases)} conversaciones de prueba (preguntas y conclusiones) "
                        f"van a {info.provider}/{info.model}: costo máximo estimado {cost} (cota superior)."
                    )
                _confirm_sending(
                    yes=yes, what="Los textos de las conversaciones de prueba salen del servidor."
                )
                return True

            key = f"{analyzer}/{retrieval}"
            label = f"{info.provider}/{info.model}" if info else analyzer
            result = await module.follow_ups(analyzer, retrieval).execute(
                ACTOR, label=label, retrieval=retrieval, limit=limit, confirm=confirm
            )
            m = result.metrics
            typer.echo(
                f"Seguimientos ({key}): acierto@10 {_pct(m['hit_at_10'])}, MRR {m['mrr']}, "
                f"reformuladas {_pct(m['reformulated_rate'])}, combinadas {_pct(m['combined_rate'])}"
            )
            if m["causes"]:
                typer.echo(f"  causas: {m['causes']}")
            if analyzer == "real":
                typer.echo(
                    f"  demora p50 {m['latency_p50_ms']} ms, p95 {m['latency_p95_ms']} ms; "
                    f"costo {_small_money(m['cost_usd'])}"
                )
            if result.stopped_because:
                typer.secho(
                    f"Se detuvo tras {_GIVE_UP_AFTER} rechazos seguidos ({result.stopped_because}): "
                    f"quedaron {result.not_run} SIN enviar.",
                    fg=typer.colors.RED,
                    err=True,
                )
            if report:
                json_path, md_path = module.follow_up_store.write_report(result)
                typer.echo(f"Informe: {json_path} y {md_path}")
            if write_baseline:
                module.follow_up_store.write_baseline(key, result, reason=reason or "")
                typer.secho("Línea base de seguimientos escrita y registrada en CHANGELOG.md.")
            if check_baseline:
                baseline = module.follow_up_store.read_baseline(key)
                worse = compare_follow_ups(result.metrics, baseline, tolerance=tolerance)
                if worse:
                    typer.secho("EMPEORÓ respecto de la línea base:", fg=typer.colors.RED, err=True)
                    for r in worse:
                        typer.echo(f"  - {r.metric}: {r.baseline} → {r.current}", err=True)
                    return 1
                typer.secho("Sin empeoramientos respecto de la línea base.", fg=typer.colors.GREEN)
            return _STOPPED_EXIT_CODE if result.stopped_because else 0

        code = run(action)
        if code:
            raise typer.Exit(code)

    return app
