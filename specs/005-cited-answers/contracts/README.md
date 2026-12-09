# Contratos — spec 005

Interfaces nuevas: dos rutas HTTP, una CLI (`drtc-consult`) y el puerto interno `AnswerGenerator`. Ninguna cambia la API existente
(`/search`, `/lookup`, el lector); el contrato OpenAPI crece con las rutas nuevas (`make openapi`).

Reglas comunes a **todas** las rutas:

- La pregunta viaja en el **cuerpo** (`POST`, JSON), **nunca** en la dirección (el registro de acceso de `uvicorn` y de `nginx` no la vería, pero tampoco el `Referer`).
- El texto de la pregunta y de la respuesta **no aparece** en registros, errores ni cuerpos 422 (el campo `input` de pydantic se elimina, como en `/search`).
- Errores en `application/problem+json` (RFC 9457) con `code` estable y `request_id`.
- `X-Session-Id` (opcional, UUID) alimenta el límite por sesión; sin él, la persona es anónima y comparte el límite global.

## 1. `POST /api/v1/consultations` — resultado final de una vez

**Solicitud**

```json
{ "question": "¿Cuándo se cancela la habilitación de un vehículo? Mi DNI es 45678912." }
```

| Campo | Regla |
|---|---|
| `question` | texto, tras `strip` de **1 a 600** caracteres; fuera de rango ⇒ `422` `question_invalid` |

**Respuesta `200`** (siempre que la consulta se procese; una abstención **no** es un error):

```json
{
  "outcome": "answer",
  "request_id": "f58609f3b907132403938d60e5d23179",
  "redactions": [{ "kind": "dni", "count": 1 }],
  "sources": [
    {
      "id": "E1",
      "citation": "D.S. N.° 017-2009-MTC, art. 70",
      "citation_formal": "Decreto Supremo N.° 017-2009-MTC, …, art. 70. Edición: … (edición no verificada frente a la fuente oficial). Fuente: …pdf, p. 41 del PDF.",
      "instrument_id": "ds-017-2009-mtc",
      "instrument_short_name": "RENAT (DS 017-2009-MTC)",
      "version_id": "ds-017-2009-mtc@2017-01",
      "edition_label": "Edición del MTC actualizada al 04-01-2017",
      "verification_status": "unverified",
      "may_be_presented_as_current": false,
      "path": "articulo:70",
      "unit_path": "articulo:70",
      "page_start": 41,
      "page_end": 41,
      "review_warnings": [],
      "role": "support"
    }
  ],
  "answer": {
    "sections": {
      "conclusion": [
        {
          "text": "La habilitación de un vehículo se cancela cuando el transportista incumple las condiciones exigidas.",
          "kind": "rule",
          "citations": [{ "source_id": "E1", "quote": "se cancela por el incumplimiento" }]
        }
      ],
      "legal_basis": [],
      "analysis": [],
      "exceptions_and_limits": []
    },
    "omitted_claims": 0,
    "validity_statement": "Las ediciones citadas no están verificadas frente a la fuente oficial: este texto no se presenta como vigente.",
    "evidence_state": { "cited": 1, "verified_current": 0, "unverified": 1 },
    "disclaimer": "Herramienta orientativa: no constituye opinión legal oficial de la DRTC Puno."
  },
  "abstention": null,
  "generator": { "provider": "gemini", "model": "gemini-3.5-flash-lite", "demo": false }
}
```

- `answer.sections`: solo las secciones con afirmaciones válidas; `conclusion` siempre trae al menos una. La frase **«se cancela por el incumplimiento»** es la cita
  textual **ya validada** (subcadena normalizada del pasaje); `source_id` apunta a `sources[].id`. La interfaz muestra la **cita del servidor** (`sources[].citation`),
  nunca el identificador.
- `answer.omitted_claims > 0` ⇒ respuesta **parcial**: la interfaz muestra «Se omitieron N afirmaciones que no se pudieron respaldar».
- `sources[].citation` es la cita breve que se muestra; `sources[].citation_formal` es la que se copia a un documento (incluye la edición y su estado de verificación).
- En `search_degraded` y `provider_failed`, y en el evento `sources`, se listan como mucho **8** disposiciones halladas (las que coincidieron).
- `sources[].role`: `support` (respaldan la respuesta) o `related` (solo en degradación o fallo: **no** respaldan nada).

**Abstención** (`outcome = "abstention"`, `answer = null`):

```json
{
  "outcome": "abstention",
  "request_id": "…",
  "redactions": [],
  "sources": [],
  "answer": null,
  "abstention": {
    "reason": "out_of_scope",
    "message": "Las tres normas cargadas (Ley 27181, RENAT y TUO de la Ley 27444) no tratan este tema. Puede buscar por referencia o reformular la pregunta.",
    "missing_information": null
  },
  "generator": { "provider": "gemini", "model": "gemini-3.5-flash-lite", "demo": false }
}
```

| `abstention.reason` | Cuándo | `sources` |
|---|---|---|
| `out_of_scope` | el modelo declara que el tema no es de las tres normas | vacías |
| `insufficient_evidence` | sin evidencia, o el modelo declara que no alcanza | vacías |
| `unsupported_claims` | tras validar, la conclusión o el fundamento no quedaron respaldados | vacías |
| `search_degraded` | la búsqueda por significado no estuvo disponible | `related` (por palabras) |
| `provider_failed` | proveedor sin configurar, caído, bloqueado, sin cuota, tiempo agotado o respuesta inválida | `related` |

**Errores**

| Estado | `code` | Cuándo |
|---|---|---|
| `422` | `question_invalid` | vacía o de más de 600 caracteres (sin eco del texto) |
| `429` | `consultation_busy` | demasiadas consultas simultáneas |
| `429` | `rate_limited` | límite por sesión o global por minuto (`Retry-After`) |
| `429` | `daily_cap_reached` | tope diario de gasto en memoria |
| `500` | `internal_error` | inesperado; mensaje genérico y detalle solo en registros con `request_id` |

Un tope de **costo por consulta** o el **presupuesto de tiempo** no son errores: degradan a `abstention` `provider_failed` con fuentes `related`.

## 2. `POST /api/v1/consultations/stream` — con avance por etapas (SSE)

Misma solicitud. Respuesta `200` con `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`, con latidos de comentario (`: keep-alive`) del propio
`EventSourceResponse`. La respuesta **no se transmite por palabras**: se revela completa y ya validada.

```text
data: {"type":"stage","stage":"redacting"}

data: {"type":"stage","stage":"searching"}

data: {"type":"sources","sources":[{"id":"E1","citation":"D.S. N.° 017-2009-MTC, art. 70","role":"support","…":"…"}],"redactions":[{"kind":"dni","count":1}]}

data: {"type":"stage","stage":"reading"}

data: {"type":"stage","stage":"drafting"}

data: {"type":"stage","stage":"validating"}

data: {"type":"answer","outcome":"answer", …el resto de la respuesta 200 de la sección 1…}
```

- Cada evento es una línea `data:` con un JSON que lleva `type` (`stage` | `sources` | `answer` | `abstention` | `error`): **sin** el campo `event:` de SSE (se comprobó que así los tipos llegan al cliente, R17-1). FastAPI añade `Cache-Control: no-cache` y `X-Accel-Buffering: no` solo.
- Orden: `stage`(1..n) y `sources` → **exactamente uno** de `answer` | `abstention` | `error` → se cierra el flujo.
- `sources` llega **antes** de `drafting` y solo trae citas (sin texto del pasaje).
- Cerrar la conexión **cancela** el trabajo y la llamada al proveedor.
- Errores `422`/`429` (antes de empezar) se devuelven como respuesta HTTP normal (RFC 9457), no como evento.
- `error`: `{"code":"internal_error","message":"…"}` (nunca con texto de la pregunta); el resto de las fallas son `abstention` con su causa.

> **Contrato verificado (R17-1 ✅)**: `openapi-typescript` 7.13 genera los esquemas de los modelos de los eventos (la respuesta de la operación queda sin tipar, pero `components.schemas` trae `StageEvent`, `SourcesEvent`…); el cliente los toma de `core/api/models.ts` y discrimina por `type`.

## 3. CLI `drtc-consult`

```text
drtc-consult ask "<pregunta>" [--provider openai|gemini|fake] [--json] [--yes]
drtc-consult eval [--dataset golden-v1.jsonl|answers-behaviour.jsonl] [--generator oracle|adversarial|real]
                  [--retrieval lexical|hybrid] [--out evaluation/reports] [--check-baseline]
                  [--write-baseline --reason "…"] [--limit N] [--cache] [--report] [--pause S] [--yes]
```

- Todo lo que **envía texto a un proveedor externo** (`ask` y `eval --generator real`) muestra antes la **estimación** (tokens y costo, cota superior), el **aviso de datos** del proveedor
  y pide confirmación; sin `--yes` en una terminal no interactiva **no se envía nada** (salida 2).
- `eval --generator oracle|adversarial` **no usa red ni costo** (compuerta de CI). `--cache` reutiliza respuestas de evaluación guardadas en `evaluation/.cache/`.
- `eval` falla (salida 1) si alguna métrica empeora más que la tolerancia (0,02) respecto de `evaluation/answers-baseline.json`; `--write-baseline` exige `--reason` y añade una entrada a `evaluation/CHANGELOG.md`.
- El informe se escribe en `evaluation/reports/<fecha>-answers.{json,md}` (el `.md` es la hoja del revisor).

## 4. Puerto `AnswerGenerator` (aplicación)

```python
class AnswerGenerator(Protocol):
    @property
    def provider(self) -> str: ...        # "openai" | "gemini" | "fake"
    @property
    def model(self) -> str: ...           # the configured model, never an alias
    @property
    def external(self) -> bool: ...       # True when the text leaves the server
    @property
    def demo(self) -> bool: ...           # True only for the extractive demo generator (the screen says «Modo demostración»)
    @property
    def data_notice(self) -> str | None: ...
    async def generate(self, request: GenerationRequest) -> Generation: ...
```

- `GenerationRequest{question (ya con datos ocultos), evidence: EvidencePack, prompt_version}`.
- `Generation{draft: DraftAnswer, tokens_in, tokens_out, usage_estimated, latency_ms}`.
- Levanta `GenerationUnavailableError` (mensaje **fijo**, `from None`) para: proveedor sin configurar, 4xx/5xx, tiempo agotado, cuota, respuesta vacía/truncada/bloqueada, esquema inválido.
  Nunca contiene la pregunta, la respuesta ni la clave.
- Implementaciones: `ChatCompletionsAnswerGenerator` (OpenAI y Gemini), `ExtractiveAnswerGenerator` (demostración sin IA; prohibido en staging/producción),
  `OracleAnswerGenerator` y `AdversarialAnswerGenerator` (pruebas).

## 5. Puerto `EvidenceRetriever` (capa anticorrupción)

```python
class EvidenceRetriever(Protocol):
    async def retrieve(self, actor: Actor, question: str, *, max_units: int) -> RetrievedEvidence: ...
```

`RetrievedEvidence{units[], best_similarity | None, embedding_model | None, degraded: tuple[str, ...]}`; el adaptador (`consultation/infrastructure`, el **único** lugar que importa `retrieval.api` y
`legal_corpus.api`) llama a `SearchPassages` (híbrida; la referencia exacta va primero) y arma los elementos con `GetReadingUnit`.

## 5 bis. Puertos de evaluación (aplicación)

```python
class GoldenCaseSource(Protocol):      # questions of golden-v1.jsonl and the cases of answers-behaviour.jsonl
    def load(self, dataset: str) -> Sequence[EvaluationCase]: ...

class AnswersEvaluationStore(Protocol):   # baseline, report (.json and the reviewer's sheet .md) and CHANGELOG entry
    def read_baseline(self) -> Mapping[str, Any]: ...
    def write_baseline(self, metrics: Mapping[str, Any], *, reason: str) -> None: ...
    def write_report(self, report: AnswersReport) -> tuple[Path, Path]: ...
```

Los adaptadores viven en `consultation/infrastructure/` (`golden_cases.py` usa `retrieval.api`; `answers_report_files.py` escribe en `evaluation/`); la aplicación solo conoce los puertos.

## 6. Garantías de privacidad (comprobables)

1. Ningún registro, error, cuerpo 422 ni evento contiene la pregunta, la respuesta ni la clave (prueba con cadena canario en cada ruta).
2. Lo que llega al proveedor trae los datos personales estructurados ya ocultos.
3. `X-Session-Id` solo sirve para el límite por sesión; no se asocia a texto.
4. El caché de disco de evaluación existe solo en la CLI, con preguntas del golden set (datos de prueba), y está ignorado por git.
