# Contexto `consultation` — Consultas (dominio principal)

**Responsabilidad:** responder preguntas con **citas verificables** o abstenerse (spec 005; decisiones en
[ADR-0015](../../../../../docs/architecture/adr/0015-cited-answers-validation-and-providers.md)).

Regla de oro: el backend —no el modelo de IA— genera los identificadores de evidencia; ninguna cita sin validar se muestra.

## Capas

- `domain/` (Python puro, sin red): `Question` (limpieza y tope de 600 caracteres), `redact` (DNI, RUC, teléfonos, correos,
  placas), `EvidenceItem`/`EvidencePack` (IDs `E1…En`), `DraftAnswer` → `CitationValidator` → `ValidatedAnswer` o
  `Abstention` (cinco causas), `AbstentionPolicy` (tres puertas), `EvidenceState` (frase de vigencia), anclaje de cifras y
  referencias (`numbers.py`), comparación de frases (`quote.py`), precios y resultados de evaluación.
- `application/`: `AskQuestion` (`prepare` valida y aplica topes antes de abrir el flujo; `run` emite etapas y resultado),
  `ConsultationLimits` (concurrencia, ritmo, costo por pregunta y diario, en memoria), métricas sin texto,
  `RunAnswerEvaluation` (evaluación con generadores reales o falsos). Puertos en `ports.py`: `EvidenceRetriever`,
  `AnswerGenerator`, `MetricsSink`, `GoldenCaseSource`, `AnswersEvaluationStore`.
- `infrastructure/`: `ChatCompletionsAnswerGenerator` (OpenAI y Gemini por el mismo adaptador, esquema estricto, errores con
  mensaje fijo), prompt versionado (`prompts/answer.v1.md`), generadores falsos (`oracle`, `extractive`, `adversarial` y sus
  ataques), adaptador de evidencia hacia `retrieval` y `legal_corpus` (capa anticorrupción), informes y caché de evaluación.
- `presentation/`: `POST /api/v1/consultations` y `/consultations/stream` (SSE con eventos tipados; cerrar la conexión
  cancela al proveedor) y la CLI `drtc-consult` (`ask`, `eval`), que muestra estimación y aviso de datos y pide confirmación
  antes de enviar algo a un tercero.

**No se guarda ni se registra** el texto de las preguntas ni de las respuestas: solo métricas con una lista cerrada de campos.

**Spec 006**: preguntas de seguimiento (`History`, `check_reformulation`, `QueryAnalyzer` → `understand_follow_up`) y
votos (`FeedbackReceipts`, `Vote`, `RecordFeedback`, `FeedbackReport`, tabla `consultation_feedback` sin texto). La
conversación vive en el navegador; decisiones en
[ADR-0016](../../../../../docs/architecture/adr/0016-follow-ups-and-feedback.md).
