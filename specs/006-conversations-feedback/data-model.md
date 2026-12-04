# Data model: preguntas de seguimiento y votos

## Dominio (`contexts/consultation/domain`)

| Entidad | Campos | Reglas |
|---|---|---|
| `PriorTurn` | `question: str`, `conclusion: str \| None` | Limpia y ocultada al crearse; pregunta 1-600, conclusión ≤ 1.200; nunca se imprime |
| `History` | `turns: tuple[PriorTurn, ...]` | 0-3 turnos; `history_invalid` si no; `texts()` para el anclaje; `last_question` |
| `UnderstandingMode` | `original` · `reformulated` · `corrected` · `combined` | `original`: sin historial o la reformulación no cambió nada; `corrected`: la persona envió el texto corregido |
| `UnderstandingCause` | `rejected_reference` · `rejected_number` · `empty` · `too_long` · `failed` · `timeout` · `not_configured` | Solo con `combined` |
| `Understanding` | `asked: str` (ocultada), `used: str` (ocultada), `mode`, `cause` | `used` es lo que se busca y se redacta |
| `Rating` | `up` · `down` | |
| `FeedbackReason` | `citation_wrong` · `incomplete` · `not_answered` · `abstained_wrongly` · `misunderstood` · `other` | Compatibilidad con el resultado (R6) |
| `ReceiptData` | `id`, `issued_at`, `expires_at`, `outcome`, `abstention_reason`, `provider`, `model`, `prompt_version`, `claims_shown`, `claims_dropped`, `follow_up`, `understanding` | Inmutable |
| `FeedbackReceipts` | `issue(data) -> str`, `verify(token, now) -> ReceiptData` | HMAC-SHA256; `receipt_invalid` / `receipt_expired` |
| `Vote` | `receipt: ReceiptData`, `rating`, `reason`, `voted_at` | 👍 sin motivo, 👎 con motivo compatible |

Errores nuevos (código estable → RFC 9457): `history_invalid` (422), `feedback_invalid` (422), `receipt_invalid` (422),
`receipt_expired` (422), `feedback_rate_limited` (429).

## Aplicación

- `QueryAnalyzer` (puerto): `provider`, `model`, `external`, `data_notice`, `reformulate(ReformulationRequest) -> Reformulation`.
  `ReformulationRequest(question, history, prompt_version)`; `Reformulation(text, tokens_in, tokens_out, usage_estimated,
  latency_ms)`; fallos con `GenerationUnavailableError` (mensaje fijo).
- `FeedbackStore` (puerto): `upsert(vote)`, `summary(since) -> FeedbackSummary`.
- `AskQuestion.prepare(actor, raw, history=(), standalone=False) -> PreparedConsultation(question, history, standalone)`;
  `run(actor, prepared)`; eventos nuevos `UnderstandingEvent(understanding)` y `Stage.UNDERSTANDING`; `ConsultationResult` gana
  `understanding` y `receipt`.
- `RecordFeedback.execute(actor, token, rating, reason) -> RecordedVote`; `FeedbackReport.execute(since) -> FeedbackSummary`.
- `FollowUpEvaluation.execute(dataset, analyzer, retrieval) -> FollowUpReport`.

## Persistencia

`consultation_feedback` (migración `2026_12_04_0005`):

| Columna | Tipo | Restricción |
|---|---|---|
| `receipt_id` | `uuid` | PK |
| `rating` | `varchar(8)` | `CHECK IN ('up','down')` |
| `reason` | `varchar(32)` null | `CHECK` en la lista de motivos |
| `outcome` | `varchar(16)` | `CHECK IN ('answer','partial','abstention')` |
| `abstention_reason` | `varchar(32)` null | `CHECK` en las cinco causas |
| `provider` · `model` · `prompt_version` | `varchar(64)` | código, nunca texto de la persona |
| `claims_shown` · `claims_dropped` | `smallint` | ≥ 0 |
| `follow_up` | `boolean` | |
| `understanding` | `varchar(16)` | `CHECK` en los cuatro modos |
| `answered_at` · `voted_at` · `updated_at` | `timestamptz` | |

## Configuración (`bootstrap/settings.py`)

| Variable | Predeterminado | Nota |
|---|---|---|
| `DRTC_GEMINI_FAST_MODEL` | `gemini-3.5-flash-lite` | Reformulación con Gemini |
| `DRTC_OPENAI_FAST_MODEL` | `gpt-6-luna` | Reformulación con OpenAI |
| `DRTC_REFORMULATION_TIMEOUT_SECONDS` | `6` | Sin reintento |
| `DRTC_FEEDBACK_SECRET` | aleatorio por proceso en `local`/`test` | Obligatorio (≥ 32) en `staging`/`production` |
| `DRTC_FEEDBACK_RATE_PER_MINUTE` | `20` | Por sesión |

## Navegador (`sessionStorage`, clave `drtc-chatbot.conversation`)

`{ version: 1, turns: [{ id, asked, used, mode, cause, result | error, vote: { rating, reason, status } }] }`, hasta 20 turnos.
Solo texto que el servidor ya ocultó; se borra al cerrar la pestaña o con «Nueva conversación».
