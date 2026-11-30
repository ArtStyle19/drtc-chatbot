# Implementation Plan: Respuestas con citas validadas por el servidor

**Branch**: `005-cited-answers` (apilada sobre `004-hybrid-search`) | **Date**: 2026-11-20 | **Spec**: [spec.md](spec.md)

**Artefactos**: [research.md](research.md) · [data-model.md](data-model.md) · [contracts/](contracts/README.md) · [quickstart.md](quickstart.md)

**Diseño aprobado por el líder del proyecto**: `~/.claude/plans/please-lets-satart-the-fuzzy-canyon.md` (este plan lo concreta; no lo contradice).

## Summary

Se implementa el contexto `consultation` (hoy vacío): dada una pregunta, **oculta datos personales**, **recupera** con la búsqueda híbrida de la spec 004, **lee** la evidencia
completa (la unidad de lectura de cada disposición hallada, con presupuesto de texto), pide a un modelo de IA —**Gemini u OpenAI** detrás de un único puerto y un único adaptador de Chat Completions
con salida JSON estricta— un **borrador** de dictamen en el que cada afirmación cita identificadores de evidencia **que asignó el servidor**, y lo pasa por un **validador determinista**
(los ids existen; la frase literal es subcadena normalizada del pasaje; las cifras aparecen en lo citado; el modelo no declara vigencia). Lo que no se puede respaldar **no se muestra**: hay
abstención con su causa. Se entrega por dos rutas (JSON final y SSE por etapas) y una pantalla de dictamen. **La evaluación se construye antes**: compuerta determinista sin red (generador
oráculo y generador adversarial con ataques nombrados), métricas de abstención, citas y soporte en contexto, y una hoja de revisión para el revisor jurídico. No se guarda texto de preguntas
ni respuestas; solo métricas.

## Hallazgos al verificar el diseño contra el código (2026-11-20)

| Hallazgo | Efecto en el plan |
|---|---|
| `fastapi` 0.163.1 **ya trae** `fastapi.sse` (`EventSourceResponse`, `ServerSentEvent`, `KEEPALIVE_COMMENT`) | La ruta SSE usa lo nativo (sin `sse-starlette`); solo queda comprobar el OpenAPI (R17-1) |
| `openai` 3.55.1 tiene `chat.completions.parse` **fuera de `beta`**, y `reasoning_effort`, `store`, `max_completion_tokens`, `response_format` | Un adaptador con `chat.completions.parse`; **sin dependencias nuevas** |
| `ReviewFlag` tiene **cuatro** valores (`paragraph_replacement_unapplied`, `continuation_after_quote`, `duplicate_unquoted_unit`, `annex_table_unstructured`) | Solo el primero **excluye** el nodo; los otros tres viajan como `review_warnings` en la cita |
| `retrieval/api.py` exporta solo `LookupReference` y sus DTO | Se amplía (fachada), sin tocar el HTTP de `/search` |
| `SearchResult` no trae el coseno | `SearchResponse` gana `best_similarity` en la capa de aplicación |
| Un `ReadingNode` ya trae `current.citation.short`, páginas y `warnings` | El paquete de evidencias no necesita ninguna consulta nueva en `legal_corpus` |
| El esquema original decía `evidence_ids + quote` por afirmación | Se afina a **cita por cita** (`citations[{evidence_id, quote}]`): una regla puede apoyarse en dos pasajes, cada uno con su frase |
| El plan aprobado tenía dos resultados del modelo | Se añade `out_of_scope` al esquema (para la causa «fuera de alcance») |
| Spec FR-019 | Se añade: fundamento sin afirmaciones válidas ⇒ abstención |

## Decisiones de diseño

| Tema | Decisión | Por qué |
|---|---|---|
| Orden del trabajo | Evaluación → dominio (validador) → rebanada vertical con proveedor falso → compuerta → adaptador real → SSE → pantalla → corridas reales | Constitución IV; el riesgo está en el validador y en la privacidad, no en llamar a un modelo |
| Validación | Determinista en el **dominio puro**: ids, frase literal normalizada ≥ 6 palabras, anclaje numérico, red de seguridad de vigencia; conclusión o fundamento sin respaldo ⇒ abstención; otro descarte ⇒ parcial | I.2; lo que no se valida no se muestra ([R3-R5](research.md)) |
| Evidencia | Unidad de lectura completa de cada hallazgo, **solo** `ReadingNode.current`, con presupuesto de caracteres y huella del paquete | T040 de la spec 004; sin heurísticas de hermanos (VIII) ([R6](research.md)) |
| Proveedores | `ChatCompletionsAnswerGenerator` único; esquema estricto en infraestructura; modelo fijado por configuración | ADR-0006 y precedente del ADR-0014 ([R1-R2](research.md)) |
| Abstención | Tres puertas; la 1 (coseno por modelo) en **modo observación** hasta calibrar | Los datos para calibrar no existen aún ([R7](research.md)) |
| Privacidad | Ocultar identificadores estructurados antes de recuperar y de enviar; nunca texto en registros ni errores (`from None`); métricas solo | VI ([R8, R13](research.md)) |
| Gasto y abuso | Semáforo, límites por sesión y globales, tope por consulta (cota superior), tope diario en memoria, presupuesto de tiempo; desconexión cancela | Sin login (ADR-0007) y sin Redis (VIII) ([R9](research.md)) |
| Transmisión | `POST` + SSE nativo de FastAPI; valida y luego revela; dos rutas | La pregunta no puede ir en la URL ([R10](research.md)) |
| Cliente | `HttpClient` + `withFetch` + `reportProgress` + analizador SSE puro con desplazamiento; Plan B `fetch` | Conserva interceptores y cancelación ([R11](research.md)) |
| Evaluación | CLI propio `drtc-consult`; compuerta con oráculo y ataques nombrados; casos de comportamiento aparte; caché solo de evaluación | Evita el ciclo `retrieval ↔ consultation` y no toca la línea base de recuperación ([R12](research.md)) |
| Operación | Base persistente + `db-dump`/`db-restore` de los vectores | Perder los vectores costó días de cuota ([R16](research.md)) |

## Technical Context

**Language/Version**: Python 3.14 (backend), TypeScript / Angular 22 (frontend)

**Primary Dependencies**: FastAPI 0.163.1 (con `fastapi.sse`), SQLAlchemy 2.1 async + psycopg 3 (solo para leer vía `legal_corpus.api`/`retrieval.api`), `openai` 3.55.1 (ya es dependencia; también para
Gemini), pydantic 2.14, Typer; NgRx SignalStore, `@lucide/angular`. **Sin dependencias nuevas.**

**Storage**: ninguno nuevo (no hay tablas ni migración). Un archivo de caché solo de evaluación (`evaluation/.cache/`, ignorado por git).

**Testing**: pytest (dominio puro con TDD; aplicación con puertos falsos; contrato de proveedor con `httpx.MockTransport`; PostgreSQL real con `full_corpus` para recuperación y evidencia);
Vitest; Playwright + axe (API simulada **y** real con el generador de demostración). La suite nunca llama a un proveedor de IA.

**Target Platform**: servidor Linux (Docker) + navegador moderno (escritorio y móvil)

**Project Type**: aplicación web (API + SPA)

**Performance Goals**: respuesta completa p95 ≤ 15 s con proveedor real; las fuentes antes que el texto en el 100 % de las respuestas; sin proveedor, «solo fuentes» p95 < 1 s

**Constraints**: sin texto de preguntas/respuestas en ningún registro; nada no verificado como vigente; sin infraestructura nueva (Redis, colas, OCR, reranker); `fake` prohibido en staging/producción;
claves solo en `.env` (`SecretStr`); costo medio por consulta < US$ 0,05

**Scale/Scope**: 3 normas, 61 preguntas de prueba (52 con respuesta, 9 sin respuesta), ≈ 8.000 tokens de entrada por consulta

## Constitution Check

*GATE: debe pasar antes de la investigación y se revisa tras el diseño.*

| Principio | Cumplimiento |
|---|---|
| I.1 vigencia | La frase de vigencia y el estado de evidencia los **redacta el servidor** según `verification_status`; el modelo no puede afirmar vigencia (esquema + prompt + red de seguridad); SC-010 |
| I.2-3 citas | Los ids `E1…En` y la cita visible los genera el servidor; el validador comprueba id, frase literal y cifras; cada cita abre el lector en ruta y edición exactas |
| I.5 aprobación | Solo ediciones **aprobadas** (vía `legal_corpus.api`, que ya filtra); texto vigente, nunca historial |
| I.6 exacta primero | La referencia explícita va a la evidencia antes que la similitud (brazo exacto de la búsqueda) |
| I.7 abstención | Tres puertas y cinco causas con texto propio; la puerta 1 empieza en observación hasta calibrar con datos |
| I.8 material explicativo | Solo texto normativo; las afirmaciones se rotulan norma / interpretación / recomendación |
| I.9 documentos como datos | Los pasajes van delimitados como datos; el validador es el control real: el modelo no puede citar lo que no está en el paquete; tabla de ataques con orden escondida en un pasaje |
| I.10 calidad medida | Evaluación primero, línea base, compuerta; las 61 preguntas son borrador y el sprint **no afirma calidad** |
| III Clean Architecture | Dominio sin pydantic/SDK/httpx (se **añade `openai` a los prohibidos** del dominio y la aplicación); solo `consultation.infrastructure` importa el `api` de otros contextos (contrato **nuevo**); el esquema estricto vive en infraestructura |
| IV Test-first | Validador y ataques antes de la integración; `@pytest.mark.spec("005-FR-xxx")`; cobertura ≥ 80 % |
| V Cortes verticales | Etapas S0…S7 (la rebanada delgada llega en S2) |
| VI Privacidad | Datos ocultos antes de recuperar y de enviar; nunca texto en registros, URLs, errores ni 422; aviso de datos; clave en `.env` |
| VII UX accesible | Cinco abstenciones, parcial, error y carga con axe; anuncio solo de cambios de etapa; foco; teclado; móvil; «Modo demostración» |
| VIII Simplicidad | Un adaptador, sin Redis/colas/reranker/QueryAnalyzer/guardado de consultas, sin dependencias nuevas; límites en memoria |

**Re-evaluación tras el diseño**: sin violaciones. Se justifican en *Complexity Tracking* el contrato nuevo de import-linter, la CLI propia, los límites en memoria y la tabla de precios propia.

## Project Structure

### Documentación

```text
specs/005-cited-answers/
├── spec.md · plan.md · research.md · data-model.md · quickstart.md
├── contracts/{README.md, answer-draft.schema.json}
├── checklists/requirements.md
└── tasks.md            # /speckit-tasks
```

### Código

```text
backend/src/drtc_chatbot/contexts/
├── retrieval/
│   ├── api.py                       (+ SearchPassages, SearchResponse, SearchResult, SearchMode, golden set y tipos de evaluación)
│   └── application/{search_passages,dto}.py   (+ best_similarity, sin tocar el HTTP de /search)
└── consultation/
    ├── domain/
    │   ├── evidence.py     EvidenceItem, EvidencePack (huella)
    │   ├── answer.py       Claim, Citation, DraftAnswer, ValidatedAnswer, Abstention, outcomes
    │   ├── quote.py        normalizador único + coincidencia de citas textuales
    │   ├── validator.py    CitationValidator (ids, frase, cifras, vigencia, reglas de sección)
    │   ├── numbers.py      anclaje numérico
    │   ├── redaction.py    datos personales estructurados
    │   ├── abstention.py   AbstentionPolicy y causas
    │   ├── pricing.py      precios y cota superior de costo
    │   ├── validity.py     frase de vigencia y estado de evidencia (redactados por el servidor)
    │   └── errors.py       GenerationUnavailableError, QuestionInvalidError, RateLimitedError…
    ├── application/
    │   ├── ports.py        EvidenceRetriever, AnswerGenerator, Clock/limiter-like
    │   ├── evidence_pack.py    EvidencePackBuilder (presupuesto, orden, huella)
    │   ├── ask_question.py     AskQuestion → eventos tipados; topes; degradación
    │   ├── limits.py           semáforo, límites por sesión/global, topes de costo
    │   ├── run_answer_evaluation.py   métricas y compuerta
    │   └── dto.py
    ├── infrastructure/
    │   ├── retrieval_evidence.py       EvidenceRetriever sobre retrieval.api + legal_corpus.api
    │   ├── chat_completions_generator.py   OpenAI y Gemini (chat.completions.parse; mensajes fijos; from None)
    │   ├── answer_schema.py            modelo pydantic estricto (una sola definición)
    │   ├── fake_generators.py          extractivo (demostración), oráculo, adversarial
    │   ├── attacks.py                  tabla nombrada de ataques (la usan el generador adversarial, la CLI y las pruebas)
    │   ├── golden_cases.py             GoldenCaseSource sobre retrieval.api (único importador del cargador)
    │   ├── answers_report_files.py     AnswersEvaluationStore: línea base, informe .json/.md (hoja del revisor), CHANGELOG
    │   ├── prompts/answer.v1.md        prompt versionado
    │   └── eval_cache.py               caché de disco solo de evaluación
    └── presentation/
        ├── http/{router,schemas,dependencies,sse}.py   POST /consultations y /consultations/stream
        └── cli/app.py                                   drtc-consult ask | eval
backend/src/drtc_chatbot/entrypoints/cli/consult.py     (script de consola)
backend/{pyproject.toml, tests/unit/consultation/**, tests/e2e/test_consultations_api.py}
backend/src/drtc_chatbot/bootstrap/{settings,container}.py   (ConsultationModule, ConsultationCliModule, DRTC_ANSWER_*)

evaluation/
├── datasets/answers-behaviour.jsonl
├── answers-baseline.json · CHANGELOG.md (entrada)
├── reports/<fecha>-answers.{json,md}
└── .cache/   (ignorada por git)

frontend/src/app/features/consultation/
├── data-access/{consultation-api,sse-parser,consultation.store}.ts
├── feature/consultation-page.*
└── ui/{answer-card,citation-chip,stage-progress,abstention-notice,sources-list}/
frontend/src/app/{app.routes.ts (title dinámico), core/api/models.ts (+ aliases; tipos de eventos)}
frontend/e2e/{consultation.spec.ts, fixtures/consultation.ts} · frontend/nginx.conf.template (cabeceras SSE)

Makefile (consult, db-dump, db-restore) · .env.example · CLAUDE.md · docs (ADR-0015, ADR-0006 nota, rag-pipeline, security-privacy, backend, frontend, testing-strategy, glosario)
```

**Structure Decision**: se llena el contexto `consultation` (ya previsto en el mapa de contextos, con su `README.md`) y se añade la feature `consultation` al frontend, reutilizando `ValiditySeal`,
`cite-button`, `sealStatus` y el patrón de `features/search`. La evaluación de respuestas tiene su CLI en `consultation` y reutiliza el golden set vía `retrieval.api`.

## Etapas y puntos de control

Una rama (`005-cited-answers`, apilada sobre la 004), **un commit por etapa**, `make check` antes de cada commit.

| Etapa | Qué | Punto de control |
|---|---|---|
| **S0** | Esta especificación y planificación; `/speckit-tasks` y `/speckit-analyze`; ADR-0015; notas en ADR-0006, `.env.example` y docs; base persistente; **tres pruebas de concepto** ([R17](research.md)) | Resultados escritos en `research.md`; `analyze` sin hallazgos críticos |
| **S1** | Dominio con TDD: normalizador, validador, anclaje numérico, vigencia, redacción, abstención, precios | ≥ 95 % de las citas del golden set coinciden (SC-003); tabla de ataques 100 % rechazada; la redacción no cambia ninguna de las 61 preguntas; contratos nuevos en verde |
| **S2** | Rebanada vertical delgada: fachada de `retrieval` + `best_similarity`, paquete de evidencias, `AskQuestion` con el generador de demostración, ruta JSON, página mínima | `make eval` y `drtc-retrieval eval --check-baseline` **sin cambios**; prueba canario; con y sin respuesta de punta a punta |
| **S3** | `drtc-consult eval`, compuerta de CI, línea base, casos de comportamiento | `answers-baseline.json` + entrada en `CHANGELOG.md`; la compuerta corre sin red |
| **S4** | `ChatCompletionsAnswerGenerator` (OpenAI y Gemini), esquema y prompt, prueba de contrato con `httpx.MockTransport`, aviso de datos | Una corrida real de ≤ 10 preguntas con Gemini **tras estimación y confirmación** |
| **S5** | Topes, tiempos, desconexión; ruta SSE | Pruebas de cancelación y de topes; OpenAPI y tipos (R17-1) |
| **S6** | Frontend: analizador SSE → store → tarjeta de dictamen → estados → Playwright + axe | Revisión visual con capturas en escritorio y móvil |
| **S7** | Corridas reales, hoja del revisor, calibración de la puerta 1 (cuando existan los vectores), documentación, `make check` + `make e2e` + e2e real, memoria del proyecto | Resumen final: SC-001…SC-011 medidos; SC-012 pendiente de personas |

## Producción (notas, no trabajo de este sprint)

Prioridad del sprint: **que funcione en local**. Lo que no es adecuado para producción (topes por proceso, `make up` sin variables de IA, límites de nginx, cierre ordenado, pool de conexiones, dimensiones de pgvector, autenticación y política de datos) está registrado con su camino en [research R19](research.md); ninguna de esas notas añade tareas, salvo pasar la configuración de IA al contenedor en el cierre (T076).

## Complexity Tracking

| Adición | Por qué es necesaria | Alternativa más simple descartada |
|---|---|---|
| Contrato nuevo de import-linter (solo `consultation.infrastructure` importa el `api` de otros contextos) y `openai` prohibido en dominio/aplicación | El contrato de independencia permite hoy importar el `api` de otro contexto desde cualquier capa; CLAUDE.md prohíbe `openai` en el dominio pero el linter no lo hace cumplir | Confiar en la revisión: ya falló una vez en la spec 004 (presentación importando infraestructura) |
| CLI propio `drtc-consult` | La evaluación de respuestas necesita el contexto `consultation`; ponerla en `retrieval` crearía un ciclo entre contextos | Un solo CLI: violaría el contrato de contextos |
| Límites y topes **en memoria** | Sin login, cualquiera dispara gasto; una red de seguridad basta | Redis/colas: prohibidos sin una spec (VIII) |
| `pricing.py` propio en `consultation` | `consultation` no puede importar el dominio de `retrieval` (solo su `api`) y los precios de chat son otros | Compartir el módulo: viola el contrato |
| Tres generadores falsos (demostración, oráculo, adversarial) | El oráculo prueba el flujo feliz sin mezclar fallos de recuperación; el adversarial prueba que nada falso pasa; el de demostración permite probar la pantalla sin clave | Un solo falso: no distingue «el flujo funciona» de «el validador rechaza» |
