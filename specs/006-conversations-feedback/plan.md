# Implementation Plan: Preguntas de seguimiento y votos sobre las respuestas

**Branch**: `006-conversations-feedback` (apilada sobre `005-cited-answers`) | **Date**: 2026-12-04 | **Spec**: [spec.md](spec.md)

**Artefactos**: [research.md](research.md) · [data-model.md](data-model.md) · [contracts/](contracts/README.md) · [quickstart.md](quickstart.md)

**Diseño aprobado por el líder del proyecto**: `~/.claude/plans/please-lets-satart-the-fuzzy-canyon.md` (este plan lo concreta).

## Summary

Una consulta puede traer la **conversación previa** de la pestaña (hasta 3 turnos: pregunta ya ocultada y conclusión validada). Si
la trae, un puerto nuevo `QueryAnalyzer` pide a un modelo rápido una **pregunta completa**; una regla de dominio sin red la rechaza si
agrega referencias legales o cifras que nadie escribió, y en ese caso (o si falla o tarda) se busca con «pregunta anterior + nueva»
sin abstenerse. Desde ahí el flujo es **el de la spec 005 sin cambios**: el modelo que redacta recibe solo la pregunta completa y la
evidencia nueva, y el validador solo acepta citas a esa evidencia. La pantalla pasa a ser una conversación guardada en
`sessionStorage`. Cada resultado trae un **comprobante firmado** (HMAC) con sus datos técnicos; con él, 👍/👎 se registran en una
tabla **sin texto** (`consultation_feedback`) y un comando resume la satisfacción. La evaluación se construye antes: conversaciones de
prueba, comparación sin red de cuatro formas de entender el seguimiento, y ataques nuevos en la compuerta.

## Hallazgos al verificar el diseño contra el código (2026-12-04)

| Hallazgo | Efecto en el plan |
|---|---|
| **Fallo latente de la 005**: `retrieval.domain.query.validate_query` acepta 300 caracteres y la consulta admite 600; una pregunta de 301-600 caracteres termina en `internal_error` (el caso `b-long` tiene 601 y por eso no lo vio) | Primera tarea, con prueba de regresión: la búsqueda interna acepta 600 y el cuadro de «Buscar en el texto» sigue en 300 |
| `AskQuestion.run` es un generador de eventos con un único evento final; `prepare` aplica topes antes de abrir el flujo | El historial y el modo «corregida» entran por `prepare`; la reformulación es una etapa más dentro de `run` |
| `numbers.ungrounded(text, grounding_texts)` ya detecta cifras e identificadores legales no anclados | La regla de la reformulación lo reutiliza: anclaje = pregunta nueva + conversación |
| `ChatCompletionsAnswerGenerator` mezcla la llamada (errores con mensaje fijo, sin `__context__`) con la respuesta | Se extrae la llamada estructurada a un ayudante común; el analizador la reutiliza con su propio esquema |
| `DRTC_OPENAI_FAST_MODEL` está «reservado» en la 005 pero **no existe** en `settings.py` | Se crean `openai_fast_model` y `gemini_fast_model` |
| El `request_id` puede venir del cliente (`X-Request-ID` válido) | El voto no se ata al `request_id`: el comprobante lleva su propio identificador aleatorio |
| `consultation` no tiene persistencia | Primera tabla del contexto: modelo ORM propio, migración `0005`, adaptador detrás de un puerto |
| El resultado no devuelve el texto ocultado de la pregunta | Se añade `question` (`asked` ocultada, `used`, `mode`) para que el navegador guarde solo texto ya ocultado |

## Decisiones de diseño

| Tema | Decisión | Por qué |
|---|---|---|
| Orden | Fallo de 300 → evaluación (conjunto + comparación sin red) → dominio → aplicación con analizadores falsos → HTTP/SSE → adaptador real → pantalla (P1) → votos (P2) → corridas reales | Constitución IV; P1 demostrable antes de P2 |
| Historial | Llega en el cuerpo, ≤ 3 turnos, pregunta ≤ 600 y conclusión ≤ 1.200 caracteres; si excede, 422 `history_invalid` sin eco; se vuelve a ocultar | Spec FR-001, FR-008, FR-011 ([R1](research.md)) |
| Reformulación | `QueryAnalyzer.reformulate` con esquema estricto `{standalone_question}`; solo con historial y sin «corregida»; modelo rápido; tiempo límite propio (6 s) | FR-002 ([R2](research.md)) |
| Regla de anclaje | Dominio: sin referencias ni cifras nuevas, no vacía, ≤ 600; si no, modo `combined` | I.6, FR-003/004 ([R3](research.md)) |
| Redacción | El generador recibe la pregunta completa; la conversación **no** viaja; `answer.v1` no cambia | FR-005; la línea base de respuestas no se mueve |
| Comprobante | `payload.firma` con HMAC-SHA256 (biblioteca estándar), vence a las 24 h; secreto `DRTC_FEEDBACK_SECRET` (aleatorio por proceso en local, obligatorio en staging/producción) | FR-015 ([R5](research.md)) |
| Votos | Tabla `consultation_feedback` con clave el id del comprobante (votar otra vez actualiza); tope de ritmo en memoria | FR-014/016/017 ([R6](research.md)) |
| Pantalla | `ConsultationStore` pasa a manejar turnos; `ConversationStorage` (SSR-safe) en `sessionStorage`; componentes `understood-note` y `feedback-buttons` | FR-019/020 ([R8](research.md)) |
| Sin infraestructura nueva | Ni Redis ni colas; sin dependencias nuevas | V, VIII |

## Technical Context

**Language/Version**: Python 3.14 (backend), TypeScript / Angular 22 (frontend)
**Primary Dependencies**: FastAPI (`fastapi.sse`), SQLAlchemy async + Alembic, `openai` (Chat Completions, también para Gemini), NgRx SignalStore
**Storage**: PostgreSQL 18 + pgvector; tabla nueva `consultation_feedback` (sin texto). Conversación: `sessionStorage` del navegador
**Testing**: pytest (unit, integración con testcontainers, e2e), Vitest, Playwright + axe; compuertas sin red
**Target Platform**: Linux (contenedores), navegadores modernos
**Project Type**: aplicación web (monorepo `backend/` + `frontend/`)
**Performance Goals**: reformulación ≤ 4 s p95 añadidos (SC-004); 0 s en la primera pregunta
**Constraints**: nada de texto guardado ni registrado; ningún envío a un proveedor sin confirmación en corridas manuales
**Scale/Scope**: piloto interno (2-4 personas del equipo, decenas de usuarios de la DRTC)

## Constitution Check

| Principio | Cómo se cumple |
|---|---|
| I.2 citas del servidor | El historial nunca entra al paquete de evidencias ni al validador; la redacción no lo recibe |
| I.6 referencia exacta | La reformulación no puede introducir referencias: si lo hace se descarta (dominio, probado) |
| I.7 abstención | Igual que la 005; una reformulación fallida degrada, no inventa |
| I.9 datos no confiables | Historial delimitado y escapado en el prompt del analizador; ataques en la compuerta |
| II spec antes | Esta spec; ADR-0016 |
| III capas | `QueryAnalyzer` y `FeedbackStore` son puertos de `application`; HMAC en dominio (biblioteca estándar); import-linter |
| IV evaluación primero | Conversaciones de prueba y comparación sin red antes del adaptador real |
| V cortes verticales | P1 de punta a punta, luego P2 |
| VI privacidad | Conversación solo en el navegador y ya ocultada; votos sin texto; canario en base, registros y errores |
| VII accesibilidad | axe en los estados nuevos, teclado, anuncios |
| VIII simplicidad | Sin dependencias ni infraestructura nuevas; métricas de costo y demora de la reformulación |

Sin violaciones.

## Project Structure

### Documentación

```text
specs/006-conversations-feedback/
├── spec.md · plan.md · research.md · data-model.md · quickstart.md · tasks.md
├── contracts/README.md
└── checklists/requirements.md
docs/architecture/adr/0016-follow-ups-and-feedback.md
evaluation/datasets/follow-ups.{jsonl,schema.json} · evaluation/follow-ups-baseline.json
```

### Código

```text
backend/src/drtc_chatbot/contexts/consultation/
├── domain/conversation.py        PriorTurn, History (topes, re-ocultación), Understanding (modo)
├── domain/reformulation.py       check_reformulation (anclaje), combined_question
├── domain/feedback.py            Rating, FeedbackReason, ReceiptData, FeedbackReceipts (HMAC), Vote
├── application/ports.py          + QueryAnalyzer, FeedbackStore
├── application/ask_question.py   historial → etapa «understanding» → flujo de la 005; comprobante en el resultado
├── application/record_feedback.py · application/feedback_report.py · application/followup_evaluation.py
├── infrastructure/structured_call.py      llamada común de Chat Completions (errores fijos)
├── infrastructure/chat_completions_analyzer.py · prompts/reformulate.v1.md
├── infrastructure/fake_analyzers.py       demo, oráculo, adversariales
├── infrastructure/models.py · sql_feedback.py
├── presentation/http/{schemas,router,dependencies}.py   history, question, receipt; POST /consultations/feedback
└── presentation/cli/app.py                eval-followups, feedback-report
backend/migrations/versions/2026_12_04_0005_consultation_feedback.py
backend/src/drtc_chatbot/contexts/retrieval/domain/query.py   600 para uso interno (fallo latente)

frontend/src/app/features/consultation/
├── data-access/{consultation.store,consultation-api,conversation-storage,feedback-api}.ts
├── feature/consultation-page.{ts,html,css}
└── ui/{understood-note,feedback-buttons}/
```

## Etapas y puntos de control

| Etapa | Contenido | Punto de control |
|---|---|---|
| S0 | Fallo de 300; ADR-0016 propuesta; conjunto de conversaciones de prueba | Prueba de regresión; esquema del conjunto validado |
| S1 | Dominio: historial, regla de anclaje, comprobantes (TDD) | Pruebas de dominio |
| S2 | Aplicación + analizadores falsos + evaluación de seguimiento sin red + línea base | `drtc-consult eval-followups` en las cuatro formas |
| S3 | HTTP/SSE + contrato + adaptador real (transporte simulado) | Pruebas de ruta y flujo; `make openapi` |
| S4 | Pantalla de conversación (P1) + e2e | Vitest, Playwright + axe; capturas SSE regeneradas |
| S5 | Votos: tabla, caso de uso, ruta, informe (P2) | Integración con PostgreSQL; canario |
| S6 | Votos en pantalla | Vitest, Playwright + axe |
| S7 | Corridas reales (con confirmación), documentación, cierre | `make check`, `make e2e`, compuertas, `make up` aislado |

## Producción (notas, no trabajo de este sprint)

- El secreto del comprobante debe ser el mismo en todas las réplicas (si no, un voto puede caer en otra réplica y rechazarse).
- El tope de ritmo de los votos es en memoria y por proceso, como el de las consultas.
- La tabla de votos crece sin límite: retención (p. ej. 2 años) cuando haya política.

## Complexity Tracking

Sin desviaciones que justificar.
