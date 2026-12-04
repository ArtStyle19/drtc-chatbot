# Tasks: Preguntas de seguimiento y votos

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md),
[contracts/](contracts/README.md) · `[P]` = paralelizable · `[US1]` seguimiento, `[US2]` votos.

Las pruebas de aceptación llevan `@pytest.mark.spec("006-FR-xxx")`. **Regla del sprint**: nada se envía a un proveedor externo sin
mostrar antes estimación y aviso de datos y recibir un sí; un sí cubre solo lo mostrado.

## S0 · Preparación

- [x] T001 Fallo latente de la 005 (R4): `retrieval.domain.query.MAX_QUERY_CHARS = 600`; el cuadro de búsqueda y la búsqueda por
  referencia conservan 300 con `SEARCH_BOX_MAX_CHARS`; prueba de regresión: una consulta de 450 caracteres llega a buscar y no
  termina en `internal_error`; `/search` sigue rechazando 301
- [x] T002 [P] ADR-0016 propuesta y fila en el índice
- [x] T003 [P] `evaluation/datasets/follow-ups.{schema.json,jsonl}`: ≥ 15 conversaciones borrador sobre pares del golden set (turno
  previo con su conclusión, seguimiento dependiente, pregunta completa esperada, disposición esperada); prueba de coherencia con el
  corpus (`docker`)
- [ ] T004 [P] Configuración: `gemini_fast_model`, `openai_fast_model`, `reformulation_timeout_seconds`, `feedback_secret`
  (obligatorio en staging/producción), `feedback_rate_per_minute`; `.env.example`

## S1 · Dominio (TDD)

- [x] T005 [US1] `domain/conversation.py`: `PriorTurn`, `History` (topes, limpieza, re-ocultación, `history_invalid`, sin repr de texto),
  `UnderstandingMode`, `UnderstandingCause`, `Understanding`
- [x] T006 [US1] `domain/reformulation.py`: `check_reformulation` (vacía, larga, referencia o cifra nueva) y `combined_question`
- [x] T007 [US2] `domain/feedback.py`: `Rating`, `FeedbackReason`, `ReceiptData`, `FeedbackReceipts` (emitir, verificar, vencida,
  alterada, otra firma, forma inválida), `Vote.create` (reglas de motivo); errores con código estable y su RFC 9457

## S2 · Aplicación y evaluación sin red [US1]

- [ ] T008 Puerto `QueryAnalyzer` y DTO; analizadores falsos: demostración, oráculo, adversariales (artículo, cifra, vacío, falla)
- [ ] T009 `AskQuestion`: `prepare(actor, raw, history, standalone)`; etapa y evento `understanding`; modos y causas; tiempo límite
  propio; costo de la reformulación en los topes; `question` y `receipt` en el resultado; métricas nuevas (lista cerrada)
- [ ] T010 `FollowUpEvaluation` + `drtc-consult eval-followups` (none, combined, oracle, real; lexical, hybrid; confirmación con
  estimación y aviso; `--report`, línea base `evaluation/follow-ups-baseline.json` con `--reason` y CHANGELOG)
- [ ] T011 Ataques nuevos en la compuerta (analizadores adversariales, conversación con instrucciones); prueba `docker` de la
  compuerta de seguimiento (`tests/e2e/test_followups_gate.py`)

## S3 · HTTP, contrato y proveedor real [US1]

- [ ] T012 Esquemas y rutas: `history`, `standalone`, `question`, `feedback`, evento `understanding`, 422 `history_invalid`; pruebas
  de ruta y de flujo; canario de privacidad con historial
- [ ] T013 `infrastructure/structured_call.py` (llamada común, errores fijos sin `__context__`) usado por el generador y por
  `ChatCompletionsQueryAnalyzer` + `prompts/reformulate.v1.md`; transporte simulado; contenedor y `describe` con la reformulación
- [ ] T014 `make openapi`; capturas SSE regeneradas (`tests.support.capture_streams`, con un seguimiento)

## S4 · Pantalla de conversación [US1]

- [ ] T015 `ConversationStorage` (SSR-safe, `sessionStorage`, versión, tope 20, tolera fallos)
- [ ] T016 `ConsultationStore` con turnos, historial de 3, `standalone`, «Nueva conversación», recuperación al recargar
- [ ] T017 `UnderstoodNote` («Entendí tu pregunta como», «Corregir», aviso de degradación) y página en forma de conversación; aviso
  de privacidad del seguimiento; anuncio de cada turno
- [ ] T018 Playwright + axe: seguimiento, corregir, recargar, nueva conversación, degradación (escritorio y móvil)

## S5 · Votos en el servidor [US2]

- [ ] T019 Migración `0005` y modelo ORM; `SqlFeedbackStore` (upsert, resumen); prueba de integración (PostgreSQL)
- [ ] T020 `RecordFeedback` (verificar, reglas, tope de ritmo) y `FeedbackReport`; ruta `POST /consultations/feedback`; CLI
  `drtc-consult feedback-report`; canario: ningún texto en la tabla

## S6 · Votos en pantalla [US2]

- [ ] T021 `FeedbackApi` y estado del voto por turno (guardado en la conversación); `FeedbackButtons` (👍 un clic, 👎 con motivos
  según el resultado, cambiar, vencido, fallo con reintento)
- [ ] T022 Playwright + axe de los votos

## S7 · Corridas reales y cierre

- [ ] T023 Corrida real de seguimiento (con confirmación previa): `eval-followups --analyzer real --retrieval hybrid` y comparación
  con `none` y `combined`; demora añadida; informe en `evaluation/reports/`
- [ ] T024 Resultados medidos en `spec.md`; ADR-0016 aceptada
- [ ] T025 Documentación: `rag-pipeline.md`, `security-privacy.md`, `backend.md`, `frontend.md`, `testing-strategy.md`, glosario,
  mapa de contextos, README del contexto, `README.md`, roadmap, `specs/README.md`, `evaluation/README.md`, `production-notes.md`,
  `CLAUDE.md` (comandos)
- [ ] T026 Verificación final: `make check`, `make e2e`, compuertas (`eval`, `consult-eval`, seguimiento), prueba de navegador contra
  el servidor de demostración, `make up` aislado; memoria del proyecto y resumen para la persona usuaria
