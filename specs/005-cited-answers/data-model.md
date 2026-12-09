# Modelo de datos — spec 005

**No hay tablas nuevas ni migración**: una consulta es de una sola vuelta y no se persiste (decisión del líder; constitución VI). Lo que existe son
**tipos del dominio** (Python puro, inmutables), **eventos**, **métricas** (solo en registros estructurados) y **archivos de evaluación**.
El contexto `consultation` solo lee `retrieval` y `legal_corpus` a través de su `api.py`.

## Tipos del dominio (`contexts/consultation/domain/`)

### Pregunta

| Campo | Tipo | Notas |
|---|---|---|
| `raw` | texto | 1-600 caracteres tras `strip`; vacío o más largo ⇒ error de validación (`question_invalid`); **nunca se registra** |
| `redacted` | texto | `raw` con los datos personales sustituidos; es lo único que sale hacia recuperación y proveedor |
| `redactions` | lista de `(clase, cantidad)` | clases: `dni`, `ruc`, `phone`, `email`, `plate`; solo conteos, nunca los valores |

### `EvidenceItem` (elemento de evidencia)

| Campo | Notas |
|---|---|
| `id` | `E1…En`, asignado por el servidor **en orden de relevancia**; único en el paquete |
| `instrument_id`, `instrument_short_name`, `version_id`, `edition_label` | de `EditionContext` |
| `verification_status` | `verified_current` \| `unverified` \| `pending_review` \| `superseded` \| `repealed` \| `unknown`; hoy todos `unverified` |
| `path`, `unit_path`, `kind`, `label` | la disposición (nodo) y la unidad de lectura que la contiene |
| `text` | texto **vigente** completo del nodo (`ReadingNode.current.text`) |
| `page_start`, `page_end` | páginas físicas del PDF |
| `citation`, `citation_formal` | cita breve y cita formal (edición y estado de verificación) redactadas por el servidor (`ReadingNode.current.citation`) |
| `review_warnings` | códigos de `ReviewFlag` que se conservan (`continuation_after_quote`, `duplicate_unquoted_unit`, `annex_table_unstructured`); los nodos con `paragraph_replacement_unapplied` **no entran** |
| `matched` | si coincidió en la búsqueda (frente a haber entrado por contexto) |

**Reglas**: nunca se construye desde `history`; el texto no se recorta (un nodo entra entero o no entra); el orden es el de relevancia.

### `EvidencePack` (paquete de evidencias)

`items` (tupla ordenada), `content_hash` (SHA-256 del paquete: ids + `version_id` + `path` + texto, en orden), `omitted_by_budget` (nodos que no cupieron),
`best_similarity` (coseno del brazo de significado antes de la fusión, o `None` si el significado estuvo degradado), `embedding_model`, `retrieval_degraded` (códigos).
Inmutable; se identifica por su huella.

### `Claim`, `Citation`, `DraftAnswer`

- `Citation{evidence_id, quote | None}` — `quote` es la frase literal que el modelo dice haber tomado del pasaje. (En la respuesta al cliente el mismo valor se llama `source_id` y apunta a `sources[].id`: el modelo cita *evidencia*, la persona ve *fuentes*; nunca ve el identificador, ve la cita del servidor.)
- `Claim{text, kind ∈ {rule, interpretation, recommendation}, citations[]}`.
- `DraftAnswer{outcome ∈ {answer, insufficient_evidence, out_of_scope}, conclusion[], legal_basis[], analysis[], exceptions_and_limits[], missing_information | None}`.
  Es lo que **propone** el modelo; **no es visible** hasta pasar por el validador.

### Resultado de validar

- `ValidatedClaim{text, kind, citations[{evidence_id, quote | None}]}` — solo lo que sobrevivió; una afirmación con una frase errónea **no sobrevive** (no se le quita la frase: se descarta entera).
- `DroppedClaim{section, reason}` — `reason` ∈ {`unknown_evidence_id`, `quote_missing`, `quote_not_found`, `quote_too_short`, `number_not_grounded`, `validity_claim`, `no_citation`}; **sin el texto de la afirmación** (solo para métricas).
- `ValidatedAnswer{sections, omitted_claims, validity_statement, evidence_state, disclaimer}`.
  - `evidence_state{cited, verified_current, unverified}`: cuántas **disposiciones distintas** se citaron y de qué estado.
  - `validity_statement`: frase **redactada por el servidor** según los estados citados.
  - `disclaimer`: «Herramienta orientativa: no constituye opinión legal oficial de la DRTC Puno.»

### `Abstention`

`reason` ∈ {`out_of_scope`, `insufficient_evidence`, `unsupported_claims`, `search_degraded`, `provider_failed`}; `message` (texto propio de la causa, en español);
`missing_information | None`. Para `search_degraded` y `provider_failed` el resultado también trae `sources` con `role = related` (no respaldan una respuesta).

### `ConsultationOutcome`

`outcome ∈ {answer, abstention}` + `redactions` + `sources` + `generator{provider, model, demo}` + `request_id`. Es lo que devuelven las dos rutas.

## Transiciones de una consulta

```text
recibida ─► validada(600) ─► ocultar datos personales ─► recuperar (búsqueda híbrida + referencia exacta)
   │                                                          │
   │ (400/422 pregunta inválida)                              ├─ significado degradado ─────────────► abstención `search_degraded` (+ fuentes «relacionadas»)
   │                                                          ├─ sin evidencia ─────────────────────► abstención `insufficient_evidence`
   │                                                          ▼
   │                                              leer evidencia (paquete + huella)
   │                                                          │  puerta 1 (modo observación: registra el coseno)
   │                                                          ▼
   │                                              topes de gasto ─ excedido ─► 429  |  degradar a fuentes
   │                                                          ▼
   │                                              redactar (proveedor)
   │                                                          ├─ falla / vacío / bloqueado / tiempo ─► abstención `provider_failed` (+ fuentes «relacionadas»)
   │                                                          ├─ outcome out_of_scope ───────────────► abstención `out_of_scope`
   │                                                          ├─ outcome insufficient_evidence ──────► abstención `insufficient_evidence`
   │                                                          ▼
   │                                              validar (ids, citas, cifras, vigencia)
   │                                                          ├─ conclusión o fundamento sin respaldo ► abstención `unsupported_claims`
   │                                                          ├─ se descartó algo más ───────────────► respuesta parcial (`omitted_claims = N`)
   │                                                          └─ todo respaldado ────────────────────► respuesta
   └─ el cliente se desconecta en cualquier punto ─► se cancela el trabajo y la llamada al proveedor
```

## Eventos (transmisión por etapas)

Cada evento es un modelo con un campo discriminador `type` igual al nombre de la primera columna (R17-1).

| Evento | Carga | Cuándo |
|---|---|---|
| `stage` | `{stage: redacting\|searching\|reading\|drafting\|validating}` | al empezar cada etapa |
| `sources` | `{sources[], redactions[]}` (citas del servidor, sin texto del pasaje) | cuando se hallaron las disposiciones, **antes** de redactar |
| `answer` | `ConsultationOutcome` con `outcome = answer` | solo tras validar |
| `abstention` | `ConsultationOutcome` con `outcome = abstention` | cualquiera de las cinco causas |
| `error` | `{code, message}` (RFC 9457 resumido) | error inesperado; nunca con el texto de la pregunta |

Formato exacto: [contracts/README.md](contracts/README.md).

## Métricas por consulta (solo registros estructurados; **nunca** el texto)

`request_id`, `outcome`, `abstention_reason`, `provider`, `model` (el configurado, no un alias), `prompt_version`, `prompt_hash`, `evidence_hash`,
`evidence_items`, `omitted_by_budget`, `best_similarity`, `embedding_model`, `redactions` (conteos por clase), `claims_validated`, `claims_dropped`
(por motivo), `omitted_claims`, `tokens_in`, `tokens_out`, `usage_estimated`, `cost_usd` (o `null`), `latency_ms` por etapa
(`retrieve`, `evidence`, `draft`, `validate`, `total`), `question_chars` (largo), `degraded` (códigos), `gate1_observed` (verdadero/falso).

Pruebas: ningún valor de estos campos puede contener la pregunta, la respuesta ni un fragmento (canario).

## Configuración (`bootstrap/settings.py`)

| Variable | Por defecto | Notas |
|---|---|---|
| `DRTC_ANSWER_PROVIDER` | `none` | `openai` \| `gemini` \| `fake` \| `none`; **explícito** (no se elige por la presencia de una clave); `fake` prohibido en staging/producción; `none` ⇒ solo fuentes con aviso |
| `DRTC_OPENAI_ANSWER_MODEL` | `gpt-6-luna` | ya existe en `.env` |
| `DRTC_GEMINI_ANSWER_MODEL` | `gemini-3.5-flash-lite` | `gemini-3.8-flash` no respondió en el plan gratuito (503/429, 2026-11-30) |
| `DRTC_ANSWER_REASONING_EFFORT` | `low` | |
| `DRTC_ANSWER_MAX_OUTPUT_TOKENS` | `16000` | incluye razonamiento |
| `DRTC_ANSWER_TIMEOUT_SECONDS` | `40` | una llamada al proveedor |
| `DRTC_CONSULTATION_TOTAL_TIMEOUT_SECONDS` | `60` | presupuesto total |
| `DRTC_ANSWER_EVIDENCE_MAX_CHARS` | `24000` | presupuesto del paquete |
| `DRTC_ANSWER_MAX_CONCURRENT` | `4` | semáforo |
| `DRTC_ANSWER_SESSION_RATE_PER_MINUTE` / `DRTC_ANSWER_GLOBAL_RATE_PER_MINUTE` | `6` / `30` | |
| `DRTC_ANSWER_MAX_COST_PER_QUERY_USD` / `DRTC_ANSWER_DAILY_COST_CAP_USD` | `0.10` / `5.0` | cota superior por consulta; tope diario en memoria |
| `DRTC_ABSTENTION_ENFORCE` | `false` | modo observación de la puerta 1 |
| `DRTC_ABSTENTION_MIN_SIMILARITY_BY_MODEL` | `{}` | JSON `{"gemini-embedding-2": 0.7}`; se llena al calibrar |
| `DRTC_AI_DATA_POLICY_ACCEPTED` | `false` | en producción un proveedor externo exige `true` |

Las claves (`DRTC_OPENAI_API_KEY`, `DRTC_GEMINI_API_KEY`) ya existen como `SecretStr`.

## Archivos de evaluación

- **`evaluation/datasets/answers-behaviour.jsonl`** (una línea por caso): `{id, question, kind ∈ {pii, near_miss, long, comparison, nonexistent_reference, historical_date},
  expect{outcome, reason?, redacted_kinds?}, review_status, notes}`. Los ataques por orden escondida **en un pasaje** viven en la tabla del generador adversarial
  (pruebas unitarias), no aquí.
- **`evaluation/answers-baseline.json`**: `{dataset, generator: "oracle", retrieval: "lexical", metrics{validated_rate, rejected_attacks_rate, support_in_context@K, ...}, generated_at, commit}`;
  cambiarla exige `--reason` y una entrada en `evaluation/CHANGELOG.md`.
- **`evaluation/reports/<fecha>-answers.{json,md}`**: informe de una corrida; el `.md` es la **hoja del revisor** (pregunta, respuesta, citas, pasajes).
- **`evaluation/.cache/`** (ignorada por git): respuestas de proveedor **solo de evaluación**, clave = huella de pregunta + paquete + versión del prompt + modelo.
