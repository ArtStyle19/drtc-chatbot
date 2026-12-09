# Research: preguntas de seguimiento y votos

Cada decisión: **Decisión**, **Por qué**, **Alternativas descartadas**.

## R1. Forma y topes del historial

- **Decisión**: el cuerpo de la consulta admite `history`: lista de hasta 3 turnos `{question, conclusion}` en orden cronológico.
  `question` es la pregunta **completa** con la que se respondió ese turno (`question.used` del resultado anterior, ya ocultada),
  1-600 caracteres; `conclusion` es el texto de las afirmaciones de la Conclusión validada, unido, ≤ 1.200 caracteres, o `null` si
  el turno fue una abstención. Más turnos o campos más largos ⇒ 422 `history_invalid` (sin eco). El servidor limpia y vuelve a
  ocultar todo el historial con `redact` antes de usarlo.
- **Por qué**: la conversación vive en el navegador (decisión de la persona usuaria); el navegador recorta a los 3 últimos y la
  conclusión al tope, y el servidor no confía en él. Guardar la pregunta **usada** (no la escrita) hace que cada turno se entienda
  solo, de modo que 3 turnos bastan.
- **Descartado**: enviar la respuesta entera (más texto a Google sin mejora clara para buscar); guardar el historial en el
  servidor (descartado por la persona usuaria); recortar en silencio en el servidor (oculta errores del cliente).

## R2. Reformulación con `QueryAnalyzer`

- **Decisión**: puerto `QueryAnalyzer.reformulate(ReformulationRequest) -> Reformulation` con `provider`, `model`, `external`,
  `data_notice`. Adaptador `ChatCompletionsQueryAnalyzer` (OpenAI y Gemini) con esquema estricto
  `{"standalone_question": string}` y prompt versionado `reformulate.v1` (en la conversación: «reescribe la última pregunta para que
  se entienda sola; no respondas; no agregues artículos, normas ni cifras que no aparezcan; si ya se entiende sola, devuélvela
  igual»). La conversación va delimitada y escapada como dato. Modelo rápido por proveedor (`DRTC_GEMINI_FAST_MODEL`,
  predeterminado `gemini-3.5-flash-lite`; `DRTC_OPENAI_FAST_MODEL`, predeterminado `gpt-6-luna`; los dos son los más baratos con precio conocido en `pricing.py`: un modelo sin precio no se usa), esfuerzo de razonamiento
  mínimo, 1.000 tokens de salida, tiempo límite `DRTC_REFORMULATION_TIMEOUT_SECONDS` = 6 s, **sin reintento** (degradar es mejor
  que esperar). Se llama solo si hay historial y el modo no es «corregida».
- **Por qué**: decisión de la persona usuaria (llamada extra). Un solo adaptador para los dos proveedores, como en la 005.
- **Descartado**: reformular siempre (añade demora a la primera pregunta); reutilizar el modelo que redacta (más caro y lento);
  pedir al modelo que también clasifique la intención (`QueryIntent`, fuera de alcance).
- **Proveedor `fake`**: analizador de demostración determinista (`ContextJoiningAnalyzer`): si la pregunta nueva se entiende sola
  (> 8 palabras y sin pronombre inicial) la devuelve; si no, «‹nueva› (sobre: ‹pregunta anterior›)». Con `none` no hay analizador y
  se usa el modo combinado.

## R3. Regla de anclaje de la reformulación (dominio, sin red)

- **Decisión**: `check_reformulation(candidate, question, history)` acepta si: no vacía tras limpiar; ≤ 600 caracteres; y
  `numbers.ungrounded(candidate, [question, *turn.question, *turn.conclusion])` está vacío (ni cifras ni identificadores legales
  nuevos). El resultado se vuelve a pasar por `redact`. Si no se acepta, o el analizador falla o tarda, el modo es `combined`:
  `combined_question(question, history)` = pregunta nueva + « » + la pregunta del último turno, recortada para no pasar de 600
  (siempre entra la nueva completa). Causa registrada: `rejected_reference`, `rejected_number`, `empty`, `too_long`, `failed`,
  `timeout`, `not_configured`.
- **Por qué**: I.6 (una referencia inventada se iría primero a la búsqueda exacta) y FR-003/004. Reutiliza la regla probada del
  validador.
- **Descartado**: comparar por similitud con la pregunta (no detecta un artículo cambiado); abstenerse (la persona no tiene la
  culpa de que falle la reformulación).
- **Límite aceptado**: si una conclusión **falsificada** en el navegador trae un artículo, la reformulación puede usarlo: equivale a
  que la persona lo escribiera, y la respuesta se sigue validando solo contra la evidencia encontrada.

## R4. Fallo latente: preguntas de 301-600 caracteres

- **Decisión**: `validate_query` acepta hasta 600 (`MAX_QUERY_CHARS = 600`, el de la consulta) y el cuadro de «Buscar en el texto»
  conserva su límite de 300 con su propia constante (`SEARCH_BOX_MAX_CHARS`) en la ruta HTTP y en la búsqueda por referencia.
- **Por qué**: con 300 la búsqueda lanza `InvariantViolationError` y la consulta acaba en «error inesperado». Prueba de regresión con
  una pregunta de 450 caracteres.
- **Descartado**: recortar la pregunta a 300 antes de buscar (perdería la parte que nombra la disposición).

## R5. Comprobante de voto firmado

- **Decisión**: `FeedbackReceipts(secret, clock)` en el dominio (`hmac` + `hashlib` + `base64` + `json` de la biblioteca estándar).
  Comprobante = `base64url(json(payload)) + "." + base64url(hmac_sha256(secret, parte1))`. Payload: `v` (1), `id` (uuid4 hex),
  `iat`, `exp` (+24 h), `outcome` (`answer`|`partial`|`abstention`), `reason` (causa de abstención o null), `provider`, `model`,
  `prompt` (versión), `shown`, `dropped` (afirmaciones), `follow_up` (bool), `mode` (`original`|`reformulated`|`corrected`|
  `combined`). Verificación en tiempo constante (`hmac.compare_digest`); cualquier fallo de forma o de firma ⇒ `receipt_invalid`;
  vencido ⇒ `receipt_expired`. Secreto `DRTC_FEEDBACK_SECRET` (≥ 32 caracteres); sin él, en `local`/`test` se genera uno aleatorio
  al arrancar (los votos de antes de reiniciar se rechazan) y en `staging`/`production` la configuración no arranca.
- **Por qué**: el voto no necesita que el servidor recuerde la consulta (no se guarda nada al responder) y nadie puede inventar
  datos técnicos. Sin dependencias nuevas.
- **Descartado**: guardar cada consulta al responder (contradice «no guardar»); tabla en memoria de consultas recientes (se pierde
  con reinicios y no sirve con réplicas); JWT (dependencia nueva para lo mismo).

## R6. Tabla de votos

- **Decisión**: `consultation_feedback` (migración `0005`): `receipt_id` (uuid, PK), `rating` (`up`|`down`), `reason` (código o
  null), `outcome`, `abstention_reason`, `provider`, `model`, `prompt_version`, `claims_shown`, `claims_dropped`, `follow_up`,
  `understanding`, `answered_at`, `voted_at`, `updated_at`. `INSERT … ON CONFLICT (receipt_id) DO UPDATE`. Ninguna columna de
  texto libre: todas son códigos con `CHECK` o números. Tope: 20 votos por minuto por sesión (ventana deslizante en memoria).
- **Reglas**: 👍 sin motivo; 👎 con motivo; `misunderstood` solo si `follow_up`; `abstained_wrongly` solo si fue abstención;
  `citation_wrong` e `incomplete` solo si hubo respuesta.
- **Descartado**: clave por `request_id` (lo puede fijar el cliente); comentario libre (fuera de alcance).

## R7. Etapas y eventos

- **Decisión**: etapa nueva `understanding` (después de `redacting`, solo en seguimientos) y evento `understanding` con
  `{question, mode, cause}` antes de buscar. El resultado final añade `question: {asked, used, mode}` (`asked` = lo escrito, ya
  ocultado) y `feedback: {receipt, expires_at}`. Métricas nuevas (sin texto): `follow_up`, `history_turns`, `understanding`,
  `understanding_cause`, `reformulation_ms`, tokens y costo de la reformulación (sumado al costo total).
- **Por qué**: la persona ve cómo se entendió antes de esperar la respuesta (FR-007).

## R8. Pantalla

- **Decisión**: `ConsultationStore` mantiene `turns` (pregunta ocultada, cómo se entendió, resultado, estado del voto) y el turno
  en curso; `ConversationStorage` (servicio SSR-safe sobre `sessionStorage`, clave `drtc-chatbot.conversation`, versión 1, hasta
  20 turnos) los guarda y los recupera al recargar; si el almacenamiento falla, sigue en memoria. Al enviar, el store arma el
  historial con los 3 últimos turnos terminados. «Corregir» copia `question.used` a la caja y marca `standalone`; editar o vaciar la
  caja no lo quita, enviar sí. «Nueva conversación» borra todo. Componentes nuevos: `UnderstoodNote` y `FeedbackButtons` (dos
  botones con `aria-pressed`, `fieldset` de motivos con radios tras 👎, confirmación anunciada con `LiveAnnouncer`).
- **Descartado**: `localStorage` (sobreviviría al cierre de la pestaña, contra la decisión).

## R9. Evaluación del seguimiento

- **Decisión**: `evaluation/datasets/follow-ups.jsonl` (esquema en `follow-ups.schema.json`): `id`, `turns` (`question`,
  `conclusion`), `question` (el seguimiento), `standalone` (la pregunta completa esperada; la usa el analizador oráculo), `expected`
  (`version_id`, `path` de la disposición esperada), `review_status` (`draft`). Se arma sobre pares del golden set que tratan el
  mismo tema. `drtc-consult eval-followups --analyzer none|combined|oracle|real --retrieval lexical|hybrid` mide **acierto@10 por
  unidad** del seguimiento, la tasa de degradación por causa y la demora; no redacta respuestas (no gasta en el modelo grande).
  Línea base `evaluation/follow-ups-baseline.json` (oráculo y combinado, búsqueda por palabras) con `--check-baseline` en la CI.
- **Ataques nuevos** (sin red, en la compuerta): analizador que agrega un artículo, que agrega una cifra, que devuelve vacío, que
  falla; conversación con instrucciones; comprobante alterado, vencido y con otra firma. Todos deben degradar o rechazarse.
