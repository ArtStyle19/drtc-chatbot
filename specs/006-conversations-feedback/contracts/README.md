# Contratos: preguntas de seguimiento y votos

El OpenAPI generado (`backend/openapi.json`, `make openapi`) es la fuente de verdad; aquí, lo que cambia y por qué.

## `POST /api/v1/consultations` y `POST /api/v1/consultations/stream`

Cuerpo (los campos nuevos son opcionales: un cliente de la 005 sigue funcionando):

```json
{
  "question": "¿y en qué plazo se puede apelar?",
  "history": [
    {
      "question": "¿Cuándo se cancela la habilitación vehicular?",
      "conclusion": "La habilitación vehicular se cancela cuando …"
    }
  ],
  "standalone": false
}
```

- `history`: 0-3 turnos en orden cronológico; `question` 1-600 caracteres (la pregunta **usada** del turno, ya ocultada);
  `conclusion` ≤ 1.200 caracteres o `null` (abstención). Fuera de eso: **422 `history_invalid`**, sin repetir el texto.
- `standalone`: `true` cuando la persona corrigió cómo se entendió su pregunta; no se reformula.

Resultado (cuerpo de `POST /consultations` y eventos `answer`/`abstention`), campos nuevos:

```json
{
  "question": { "asked": "¿y en qué plazo se puede apelar?", "used": "¿En qué plazo se puede apelar la cancelación de la habilitación vehicular?", "mode": "reformulated", "cause": null },
  "feedback": { "receipt": "eyJ2Ijox….Q2h…", "expires_at": "2026-12-05T15:04:05Z" }
}
```

- `question.asked`: lo que escribió la persona, **ya ocultado** (el navegador guarda esto y no el original).
- `question.mode`: `original` · `reformulated` · `corrected` · `combined`; `cause` solo con `combined`.
- `feedback.receipt`: comprobante firmado para votar (opaco para el cliente), vence a las 24 h.

Flujo SSE: etapa nueva `understanding` (solo en seguimientos, después de `redacting`) y evento nuevo, antes de buscar:

```json
{ "type": "understanding", "question": "¿En qué plazo se puede apelar …?", "mode": "reformulated", "cause": null }
```

## `POST /api/v1/consultations/feedback` (nuevo)

```json
{ "receipt": "eyJ2Ijox….Q2h…", "rating": "down", "reason": "misunderstood" }
```

- `rating`: `up` | `down`. `reason`: obligatorio con `down` y prohibido con `up`; uno de `citation_wrong`, `incomplete`,
  `not_answered`, `abstained_wrongly`, `misunderstood`, `other`, compatible con el resultado.
- **200** `{ "rating": "down", "reason": "misunderstood", "changeable_until": "…" }` (votar otra vez reemplaza).
- **422** `receipt_invalid` · `receipt_expired` · `feedback_invalid`; **429** `feedback_rate_limited` (con `Retry-After`).
- No se guarda ni se devuelve texto alguno de la consulta.

## CLI

- `drtc-consult eval-followups --analyzer none|combined|oracle|real --retrieval lexical|hybrid [--check-baseline]
  [--update-baseline --reason …] [--report]`: `real` y `hybrid` muestran estimación y aviso de datos y piden confirmación.
- `drtc-consult feedback-report [--since AAAA-MM-DD]`: proporción de 👍 y motivos de 👎 por resultado, proveedor, modelo y
  seguimiento. Lee la base; no envía nada.
