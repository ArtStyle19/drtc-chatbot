# Investigación — spec 005

Formato: **Decisión · Por qué · Alternativas**. Datos de proveedores leídos de la **documentación oficial el 2026-11-20**; lo que la
documentación no dice se marca *no documentado* y el adaptador lo trata de forma defensiva. Las pruebas de concepto (R17) están
**pendientes** a propósito: se ejecutan en la etapa S0 con su criterio de aceptación.

## R1. Un solo adaptador de Chat Completions para OpenAI y Gemini

- **Decisión**: `ChatCompletionsAnswerGenerator` (infraestructura) llama a `client.chat.completions.parse(..., response_format=<modelo pydantic>)`
  con el SDK `openai` 3.55.1 (ya instalado; `chat.completions.parse` existe fuera de `beta`). Cambian solo la **dirección** (`base_url`
  de Gemini: `https://generativelanguage.googleapis.com/v1beta/openai/`), el modelo y una **tabla de particularidades por proveedor**
  (parámetros que se envían o se omiten, cómo se lee el uso). Mismo precedente que el ADR-0014 (los embeddings de Gemini son el
  adaptador de OpenAI apuntado a otra dirección).
- **Por qué**: OpenAI documenta Structured Outputs en Chat Completions y en Responses (y recomienda Responses para proyectos nuevos);
  Gemini en su capa de compatibilidad solo ofrece Chat Completions y muestra `parse` con pydantic. Un adaptador son la mitad de
  pruebas y un único camino de errores. El puerto `AnswerGenerator` aísla un futuro cambio a Responses.
- **Particularidades verificadas**: OpenAI — `store=False` (por defecto las conversaciones se guardan para cuentas nuevas), esfuerzo de
  razonamiento con `reasoning_effort`, reservar ≥ 25.000 tokens para razonamiento + salida, `gpt-6.2-astra` rechaza `none`,
  `gpt-6-luna` por defecto `medium`; retención de registros de abuso 30 días, sin entrenamiento con datos de la API. Gemini —
  `reasoning_effort` ∈ minimal/low/medium/high (no se puede apagar el razonamiento en los modelos 3.x); en el plan gratuito el
  contenido se usa para mejorar productos.
- **No documentado (defensivo)**: `finish_reason` y bloqueos de seguridad de Gemini en la capa compatible, nombres de los campos de
  `usage`, `max_tokens` frente a `max_completion_tokens`, `temperature`/`seed`. El adaptador: no envía `temperature`; lee `usage`
  solo si está (si no, `cost = null` y `usage_estimated = true`); trata cualquier salida vacía, truncada o bloqueada como
  **fallo del proveedor** (nunca muestra nada) con a lo sumo **un** reintento acotado.
- **Alternativas**: adaptador aparte para Responses (más código y pruebas; el ADR-0006 no lo exige); SDK de Gemini nativo (otra
  dependencia); un cliente HTTP propio (reimplementa reintentos y tiempos).

## R2. Esquema de la respuesta del modelo

- **Decisión**: un esquema JSON **estricto** definido una vez en infraestructura, como modelo pydantic (el SDK lo convierte al dialecto
  estricto): `outcome` ∈ {`answer`, `insufficient_evidence`, `out_of_scope`}; cuatro secciones planas (`conclusion`, `legal_basis`, `analysis`,
  `exceptions_and_limits`), cada una una **lista de afirmaciones**; `missing_information` (texto o `null`). Una afirmación es
  `{text, kind ∈ {rule, interpretation, recommendation}, citations[{evidence_id, quote | null}]}`. Archivo de referencia:
  [contracts/answer-draft.schema.json](contracts/answer-draft.schema.json).
- **Por qué**: límites del modo estricto (todos los campos requeridos y `additionalProperties:false`; ≤ 10 niveles de anidación; sin
  `minLength`/`maxLength`); la **semántica** (longitudes, ≥ 6 palabras, ids, cifras) la valida el dominio, no el esquema. La cita
  textual va **por cita** y no por afirmación: una regla puede apoyarse en dos pasajes, cada uno con su frase.
- **Sin** un resultado «aclaración» (con una sola pregunta es un callejón sin salida) y sin `claim_type` aparte del `kind`.
- **Alternativas**: JSON libre con reparación (frágil); herramientas/función en vez de esquema (OpenAI restringe las herramientas en
  Chat Completions con algunos modelos); una sola cadena de texto con marcadores (imposible de validar por afirmación).

## R3. El validador y el normalizador de citas textuales

- **Decisión** (dominio puro, `quote.py` + `validator.py`):
  1. **Normalizador único**: NFC; comillas y apóstrofos tipográficos → rectos; guiones y rayas → `-`; `N.°`/`N°`/`Nº`/`nro.` → `n`;
     guion blando eliminado; **guion de fin de renglón** (`pala-\nbra`) unido; espacio duro y saltos → un espacio; mayúsculas → minúsculas
     (`casefold`); **las tildes se conservan** (`año` ≠ `ano`, «sí» ≠ «si»).
  2. **Coincidencia**: la frase normalizada debe ser subcadena de un ítem **que la afirmación cita**; `[...]` o `…` separan fragmentos que
     deben aparecer **en orden**; mínimo **6 palabras** en total (sin contar `[...]`) y **≥ 3 palabras por fragmento** cuando hay varios; las **comillas** (rectas, angulares, curvas) se ignoran en ambos textos.
  3. **Reglas por tipo**: `rule` exige ≥ 1 cita con frase válida; **una frase presente pero errónea (no encontrada o demasiado corta) descarta la afirmación entera** (decisión de implementación: una cita inventada indica que el modelo no es fiable en esa afirmación);
     `interpretation` y `recommendation` exigen ≥ 1 identificador existente, la frase es opcional pero, si viene, se valida igual.
  4. **Anclaje numérico** (R4) y **vigencia** (R5).
  5. **Resultado por sección**: conclusión con cualquier afirmación fallida ⇒ **abstención** (`unsupported_claims`); una sección sin
     afirmaciones válidas se omite; si se descartó algo en otras secciones ⇒ respuesta **parcial** con `omitted_claims = N`; si
     `legal_basis` queda vacía ⇒ abstención (una respuesta sin fundamento no se muestra).
- **Por qué**: lo que se comprueba es **que la frase exista en el pasaje** y **que las cifras no cambien**; que la afirmación «se
  desprenda» de la frase es un juicio semántico que el servidor no puede hacer: por eso la frase literal se muestra **siempre junto a
  la paráfrasis** y el revisor jurídico lee la hoja de revisión (R12).
- **Riesgo medido en S0 (R17-2)**: el texto sale de PDF (guiones de fin de renglón, comillas tipográficas, `N.°`); si menos del 95 % de los
  61 `supporting_text` coincide, el normalizador se afina **antes** de escribir el validador.
- **Alternativas**: coincidencia aproximada (Levenshtein): abre la puerta a frases alteradas; ignorar tildes: confunde palabras distintas.

## R4. Anclaje numérico

- **Decisión**: se extraen de la afirmación los **números en dígitos** (`15`, `1.5`, `3,5`, `30%`, `2 UIT`, `0,5 UIT`, `S/ 400`, años como `2019`) y las **cantidades en letras con cifra**
  («quince (15)» cuenta como `15`); cada número debe aparecer, normalizado, en algún ítem citado. Los números que son **parte de
  identificadores legales** (`27181`, `017-2009-MTC`, `218.2`, `art. 5`) se ignoran por contexto (preceden a «Ley», «DS», «art.», «numeral»,
  «inciso»…).
- **Límite documentado**: una cantidad escrita solo en letras («un año», «treinta días») no se coteja; la frase literal junto a la
  paráfrasis es el control.
- **Alternativas**: pedir al modelo una lista de cifras (más superficie para fallar); un LLM como juez (otra llamada, circular).

## R5. Vigencia (constitución I.1)

- **Decisión**: tres capas. (1) El **esquema y el prompt** prohíben afirmar vigencia, derogación o aplicabilidad temporal. (2) El
  **servidor redacta** la frase de vigencia y el estado de evidencia a partir del `verification_status` de las ediciones **citadas**
  («Las ediciones citadas no están verificadas frente a la fuente oficial: no se presentan como vigentes»). (3) Una **red de seguridad**
  descarta afirmaciones con `vigente`, `en vigor`, `derogad[ao]`, `rige`, `ya no aplica`, `dejó de regir` si ningún ítem citado es `verified_current`.
- **Por qué**: la red léxica **no** es el control (se le escaparían sinónimos); el control es que el modelo no tenga permiso de hablar de
  vigencia y que la única frase de vigencia que ve la persona sea la del servidor.
- **Alternativas**: dejar que el modelo califique la vigencia (viola I.1).

## R6. Evidencia (paquete de evidencias) v1

- **Decisión**: del resultado de `SearchPassages` (híbrida; hasta **8 unidades**, más la referencia explícita si la hay) se pide a
  `legal_corpus.api` el `ReadingUnit` de cada una (`GetReadingUnit`) y se usan **solo** los `ReadingNode.current` (nunca `history`).
  Un **elemento** de evidencia = un nodo (disposición) con id `E1…En` **en orden de relevancia**, texto completo, páginas, cita
  breve del servidor (`current.citation.short`), edición y `verification_status`. Se **excluyen** los nodos con
  `ReviewFlag.PARAGRAPH_REPLACEMENT_UNAPPLIED` (el texto puede traer el párrafo viejo); los otros avisos (`CONTINUATION_AFTER_QUOTE`,
  `DUPLICATE_UNQUOTED_UNIT`, `ANNEX_TABLE_UNSTRUCTURED`) **se conservan** y viajan en el elemento (`review_warnings`) para mostrarlos en la cita.
- **Presupuesto**: `DRTC_ANSWER_EVIDENCE_MAX_CHARS` (24.000 ≈ 8.000 tokens). Se llena en este orden: nodos que coincidieron en la
  búsqueda, su artículo/encabezado, el resto de la unidad en orden de documento; lo que no cabe se **cuenta** (`omitted_by_budget`).
  Un anexo de 35.000 caracteres entra solo por los nodos que coincidieron.
- **Huella**: SHA-256 del paquete ordenado (ids + versiones + rutas + textos); entra en las métricas.
- **Por qué**: es la tarea T040 de la spec 004 (aplazada a esta spec porque el formato del paquete lo define esta); sin heurísticas de
  «hermanos» (VIII). Mide **soporte en contexto@K** (R12).
- **Alternativas**: pasajes sueltos sin contexto (un literal sin su encabezado «entiéndase por» no significa nada); todo el artículo
  siempre (anexos enormes); embeddings para elegir qué parte de la unidad entra (otro sistema).

## R7. Abstención en tres puertas

- **Decisión**: **Puerta 1 (antes de gastar)**: sin evidencia, o `best_similarity` (coseno del brazo de significado antes de la fusión)
  por debajo de un umbral **por modelo de embeddings** (`DRTC_ABSTENTION_MIN_SIMILARITY_BY_MODEL`), y con `DRTC_ABSTENTION_ENFORCE=false`
  por defecto (**modo observación**: registra el coseno y no corta). Con el significado degradado no hay redacción (FR-025). **Puerta 2**:
  `outcome = insufficient_evidence` u `out_of_scope` del modelo (este último cuando la pregunta es de un tema que las tres normas no
  tratan: tributario, penal, laboral…). **Puerta 3**: tras validar, la conclusión o el fundamento no quedan respaldados.
- **Por qué observación**: los 9 casos sin respuesta tienen coseno 0,62–0,74 y el de las preguntas con respuesta aún no se conoce
  (los vectores se perdieron); un umbral sin datos o no corta nada o corta respuestas buenas. La escala del coseno **depende del
  modelo**, por eso el umbral se indexa por modelo. Se activa tras calibrar (R17 y etapa S7) con la regla «ninguna pregunta con
  respuesta bloqueada».
- **Cada causa, su texto** (FR-023): `out_of_scope`, `insufficient_evidence`, `unsupported_claims`, `search_degraded`, `provider_failed`.
- **Alternativas**: umbral fijo 0,60 (no filtra nada); LLM clasificador previo (otra llamada y otro riesgo).

## R8. Ocultar datos personales (constitución VI)

- **Decisión** (dominio puro, `redaction.py`): reconoce **DNI** (8 dígitos, suelto o tras «DNI»), **RUC** (11 dígitos que empiezan con 10, 15,
  16, 17 o 20), **teléfonos** (9 dígitos que empiezan con 9; fijos con prefijo; `+51`), **correos** y **placas** (formatos `ABC-123`, `A1B-234`, `ABC123`)
  y los reemplaza por `[DNI]`, `[RUC]`, `[TELÉFONO]`, `[CORREO]`, `[PLACA]`; devuelve cuántos y de qué clase. **No** toca: números de
  ley/decreto (`27181`, `017-2009-MTC`), `art. 218.2`, plazos, UIT. Corre **antes de la recuperación** (la búsqueda ya envía la pregunta
  al proveedor de embeddings) y antes de la redacción. Una prueba verifica que las **61 preguntas del golden set no cambian**.
- **No se pueden ocultar** los nombres propios de forma fiable; el control es el aviso en pantalla y la guía de uso.
- **Riesgo**: colisiones entre un teléfono/DNI y un número de norma o de expediente. Mitigación: contexto (palabras vecinas) y la tabla
  de pruebas con falsos positivos conocidos; se prefiere ocultar de más que de menos **solo** si el patrón es inequívoco.
- **Alternativas**: rechazar la pregunta si trae un DNI (fricción alta); NER de nombres (otra dependencia y poca fiabilidad en español jurídico).

## R9. Topes de gasto y abuso

- **Decisión** (sin Redis, todo en memoria): semáforo de **consultas simultáneas**; límite **por sesión** (`X-Session-Id`, controlado por el
  cliente: red de seguridad) y **global** por minuto; **costo por consulta** con cota superior = `tokens_entrada_estimados × precio_entrada +
  max_output_tokens × precio_salida` (si supera `DRTC_ANSWER_MAX_COST_PER_QUERY_USD` no se llama: se degrada, y **`gpt-6.2-astra` con 16.000
  tokens de salida (≈ US$ 0,70) queda rechazado con el tope por defecto**); **tope diario** en memoria (se reinicia con el proceso: red de seguridad, no
  contabilidad); **presupuesto de tiempo** total (`DRTC_CONSULTATION_TOTAL_TIMEOUT_SECONDS`, 60 s) con degradación a «solo fuentes».
  Exceder un tope responde `429` en formato RFC 9457 con un mensaje claro. **La desconexión del cliente cancela la llamada al proveedor**
  también en la ruta JSON (una tarea vigila `request.is_disconnected()`).
- **Costos de referencia por consulta** (≈ 8.000 tokens de entrada, ≤ 4.000 de salida): `gpt-6-luna` ≈ US$ 0,003 · `gemini-3.8-flash` ≈ US$ 0,02 ·
  `gpt-6.2-astra` ≈ US$ 0,22 (hasta ≈ US$ 1 si razona mucho).
- **Por qué**: sin login (ADR-0007) cualquiera con acceso a la red puede disparar gasto; la memoria del proceso basta para una red de seguridad.
- **Alternativas**: Redis/colas (prohibidos sin spec); cuota por IP (detrás de un proxy no es fiable).

## R10. Transmisión por etapas (SSE)

- **Decisión**: `POST /api/v1/consultations/stream` con `fastapi.sse.EventSourceResponse` (**verificado**: existe en la versión fijada,
  FastAPI 0.163.1, con `ServerSentEvent` y envío de `KEEPALIVE_COMMENT`). Eventos `stage`, `sources`, `answer` | `abstention` | `error`;
  la respuesta **no se transmite por palabras** (valida y luego revela). Dos rutas (JSON final y stream), no negociación por `Accept`.
  Cabeceras `Cache-Control: no-cache` y `X-Accel-Buffering: no`; `nginx` ya tiene `proxy_buffering off` y `proxy_read_timeout 300s`.
- **Riesgo**: el OpenAPI de rutas SSE puede usar `itemSchema` (OpenAPI 3.2) y el repo exporta 3.1 con `openapi-typescript` 7.13: los tipos
  de los eventos quizá no lleguen a `schema.d.ts` (R17-1). Plan B: tipos escritos a mano en `core/api/consultation-events.ts` y una prueba
  que valida capturas reales contra los modelos del backend.
- **Alternativas**: `StreamingResponse` a mano con latidos (más código); WebSocket (otra infraestructura).

## R11. Cliente de streaming en Angular

- **Decisión**: `HttpClient` con `withFetch()` (ya configurado), `observe: 'events'`, `reportProgress: true` y `responseType: 'text'`: los
  eventos `DownloadProgress` traen `partialText` **acumulado**; un **analizador SSE puro** mantiene el desplazamiento y entrega solo lo nuevo.
  Conserva los interceptores (URL base y `X-Session-Id`) y **darse de baja cancela la petición**. Probado con particiones arbitrarias (a mitad de
  UTF-8, `\r\n`, comentarios de latido, campos `data:` multilínea).
- **Plan B**: `fetch` + `ReadableStream` con `resolveApiUrl` y `BrowserSession` (como el cargador de pdf.js), si `partialText` no llegara en
  fragmentos en el navegador real (se comprueba en S6 con el servidor de pruebas lento).
- **Alternativas**: `EventSource` (solo GET y sin cabeceras: la pregunta iría en la URL, prohibido por VI).

## R12. Evaluación de respuestas (evaluación primero)

- **Decisión**: CLI propio `drtc-consult eval` (no en `retrieval`, para evitar el ciclo `retrieval ↔ consultation`; el cargador del golden set se expone por `retrieval.api`). Métricas: **abstención correcta**
  (sin respuesta → se abstiene) y **falsa abstención**; **tasa de afirmaciones descartadas**; **precisión de citas** (citas que apuntan a la disposición esperada o
  a su misma unidad) y **cobertura** (disposiciones esperadas citadas); **soporte en contexto@K** (el `supporting_text` esperado, normalizado, está en
  el paquete); latencia por etapa; tokens y costo; separando `draft`/`approved`.
- **Compuerta determinista en CI (sin red)**: (a) **oráculo** que cita lo esperado con **rutas esperadas inyectadas** (para no mezclar los fallos de
  recuperación con los del validador) ⇒ 100 % validado; (b) **tabla nombrada de ataques** del generador adversarial ⇒ 100 % rechazados: id inventado,
  cita alterada, número cambiado, afirmación de vigencia, orden escondida en un pasaje, JSON truncado, rechazo del modelo, cita de otra norma,
  frase de menos de 6 palabras, texto del historial; (c) recuperación léxica real + paquete ⇒ soporte en contexto@K ≥ línea base
  (`evaluation/answers-baseline.json`, con `--reason` y entrada en `evaluation/CHANGELOG.md`). Reloj e intervalos **inyectados**, sin `sleep`.
- **Casos de comportamiento** aparte (`evaluation/datasets/answers-behaviour.jsonl`): DNI/placa, casi-acierto, pregunta larga, comparación entre
  normas, referencia inexistente, fecha histórica. No toca `golden-v1` ni su línea base de recuperación.
- **Corridas reales**: a mano, con estimación + aviso de datos + `--yes`; **caché en disco solo para evaluación** (`evaluation/.cache/`, ignorada por
  git, clave = huella de pregunta + paquete + versión del prompt + modelo) para reanudar en el plan gratuito; la app web **nunca** guarda texto.
- **Hoja del revisor**: `evaluation/reports/<fecha>-answers.md` con pregunta, respuesta, citas y pasajes, para que la lea el revisor jurídico.
- **Alcance honesto**: las 61 preguntas son borrador; el informe lo dice y reporta borradores y aprobadas por separado.

## R13. Privacidad en errores y registros

- **Decisión**: el adaptador convierte **toda** falla del SDK y de pydantic en errores de dominio de **mensaje fijo** y los lanza con `from None`
  (el SDK y pydantic pueden repetir la entrada; `logger.exception` en `entrypoints/http/errors.py` registraría la cadena). Pruebas con una
  **cadena canario** en cada ruta de error (proveedor 4xx/5xx, tiempo agotado, esquema inválido, `LengthFinishReasonError`,
  `ContentFilterFinishReasonError`, 422, 429). Las respuestas 422 ya quitan el campo `input`. Se registra por consulta solo lo de la tabla de
  métricas ([data-model.md](data-model.md)).
- **Aviso de datos** en la CLI y en pantalla: Gemini gratuito (Google puede leer lo enviado) y OpenAI (30 días de registros de abuso; `store=false`).

## R14. Precios (cota superior; 2026-11-20)

| Modelo | Entrada (US$/1M) | Salida (US$/1M) | Nota |
|---|---|---|---|
| `gpt-6-luna` | 0,10 | 0,50 | por defecto de OpenAI; entrada en caché 0,01 |
| `gpt-6.2-astra` | 8 | 40 | rechazado por el tope de costo por defecto |
| `gemini-3.8-flash` | 0,75 | 3,75 | **sube a 1,50 / 7,50 el 2027-01-01**; por defecto de Gemini |
| `gemini-3.5-flash-lite` | 0,30 | 2,50 | alternativa barata |
| `gemini-4-hydrogen` | 1,50 | 7,50 | sin etiqueta de estabilidad en la documentación |

Los precios van en una tabla del dominio (`pricing.py`) con fecha de lectura; el modelo desconocido da `cost = null`, no una cifra inventada.

## R15. Modelos por defecto

- **Decisión**: `gpt-6-luna` (OpenAI) y `gemini-3.8-flash` (Gemini), fijados por `DRTC_OPENAI_ANSWER_MODEL` y `DRTC_GEMINI_ANSWER_MODEL`; el modelo se **registra tal
  cual se configura** (no alias); esfuerzo de razonamiento `low` por defecto (`DRTC_ANSWER_REASONING_EFFORT`); `max_output_tokens` 16.000 (incluye razonamiento).
  La elección final se confirma con la corrida real (S7). `DRTC_OPENAI_FAST_MODEL` queda **reservado** para la spec 006 (no hay `QueryAnalyzer`).

## R16. Operación

- **Base persistente**: `make dev-db` (compose, volumen `db-data`, puerto 5433); `make migrate`, `make ingest`, `make index`.
- **No volver a perder los vectores** (costaron días de cuota): `make db-dump` y `make db-restore` de la tabla `retrieval_embeddings` (≈ 35 MB; carpeta `backups/` ignorada por git).
- `make embed` diario y reanudable (se detiene solo al llegar al tope diario de Google; cada clave/proyecto aporta ≈ 1.000 textos/día).

## R17. Pruebas de concepto de la etapa S0 — PENDIENTES (no ejecutadas)

| # | Qué comprobar | Criterio de aceptación | Si falla |
|---|---|---|---|
| 1 ✅ | Que `openapi-typescript` 7.13 genere tipos de los eventos de una ruta con `EventSourceResponse` | Los tipos de `stage`/`sources`/`answer`/`abstention`/`error` aparecen en `schema.d.ts` y `make openapi` queda estable | Tipos a mano + prueba de capturas reales (R10) |
| 2 ✅ | Que los 61 `supporting_text` del golden set sean subcadena normalizada de su disposición con el normalizador de R3 | ≥ 95 % (SC-003); lista de los que fallan y por qué | Afinar el normalizador (guiones, comillas, `N.°`) antes de escribir el validador |
| 3 | Que Gemini acepte `chat.completions.parse` con el esquema de R2 (salida estricta, `reasoning_effort`, `usage`, `finish_reason`) y que OpenAI lo acepte con transporte simulado | Una llamada real **mínima** a Gemini (centavos) **solo tras mostrar la estimación y recibir confirmación**: respuesta que valida contra el esquema; se anota qué campos de `usage` y `finish_reason` vienen | Ajustar el esquema (p. ej. sin uniones nulas) o cambiar a JSON mode + validación propia |

### Resultados (2026-11-30)

- **R17-1 ✅ (tipos de eventos SSE)**: FastAPI 0.163.1 describe la ruta con `itemSchema` dentro de un documento `openapi: 3.1.0`, y el `data` de cada evento con `contentSchema`. `openapi-typescript` 7.13 **no tipa la respuesta** de la operación,
  pero **sí genera los esquemas de los modelos** de los eventos (`StageEvent`, `SourcesEvent`, `AnswerEvent`…) en `components.schemas`, y de ahí salen los tipos de `core/api/models.ts`. Con eventos **nombrados**
  (`ServerSentEvent(event="stage")`) el tipo de `data` se pierde (queda `string`). **Decisión**: los eventos son modelos pydantic con un campo discriminador `type` **dentro del JSON** (`data: {"type":"stage","stage":"searching"}`);
  el cliente discrimina por `type`. FastAPI ya envía `Cache-Control: no-cache` y `X-Accel-Buffering: no` por sí mismo y el formato es `data: <json>\n\n`. Prueba de concepto en el área de trabajo temporal (nada en el repositorio).
- **R17-2 ✅ (citas textuales frente al corpus)**: **60 de 60 citas (100 %)** de `golden-v1.jsonl` son subcadena normalizada del texto vigente de su nodo (umbral SC-003: 95 %). **Una** frase tiene menos de 6 palabras
  (`q-041`, 5): la regla de «al menos 6 palabras» se aplica a las citas del **modelo**, no al golden set. **Hallazgo sobre el texto**: la ingesta ya lo dejó limpio —de 2.880 pasajes, **0** con saltos de línea, guiones blandos,
  espacios duros, guion de fin de renglón o espacios dobles—; solo hay comillas dobles tipográficas (19 pasajes), `N.°`/`Nº` (58), una raya y un «…». **Consecuencia**: el normalizador de R3 puede ser **más simple** (comillas, rayas, ordinales,
  `[...]`/`…`, mayúsculas, espacios); la unión de guiones de fin de renglón y los guiones blandos se mantienen por seguridad pero no son necesarios hoy. **Límite**: estas frases las copié yo del corpus; no prueban la fidelidad de las citas que
  produzca un modelo (eso lo miden S3 y S7).

## R19. Notas de producción (prioridad: que funcione en local)

Decisión del líder (2026-11-30): **primero local**; lo que no sea adecuado para producción se **anota**, no se construye ahora. El diseño ya evita cerrar puertas; lo conocido:

| Tema | Hoy (local) | Qué pasa en producción | Camino |
|---|---|---|---|
| Topes de gasto y de peticiones | En **memoria, por proceso** | Con N procesos o réplicas el tope real es N veces mayor | Límite del lado del proveedor (tope de gasto del proyecto de Google/OpenAI) + `limit_req` en nginx; un almacén compartido sería otra spec (VIII). El puerto de límites ya los aísla |
| Réplicas | 1 proceso | La app **no guarda estado de consulta** (nada de sesión ni texto), así que escala en horizontal; solo los topes son por proceso | Varias réplicas detrás del proxy |
| Conexiones a la base | Pool por defecto (5 + 10) | Cada consulta toma conexiones solo para buscar y leer; **no se mantiene una sesión abierta durante la llamada al modelo** (regla de `AskQuestion`) | Pool configurable (`DRTC_DATABASE_POOL_SIZE`) cuando haya carga real |
| Proveedor caído | Cada consulta espera hasta su tiempo límite y degrada a «solo fuentes» | Con muchos usuarios todos esperarían el tiempo límite | Cortacircuitos (tras K fallos seguidos, degradar de inmediato) y proveedor alterno (Gemini ↔ OpenAI): ambos caben detrás del puerto |
| `make up` (contenedores) | El perfil `app` de `compose.yaml` **no pasa** las variables de IA al backend | Sin significado ni respuestas en el contenedor | Se corrige en el cierre (S7): `env_file` opcional |
| nginx | Sin límite de peticiones ni de tamaño de cuerpo | Cualquiera podría saturar `/api/v1/consultations` | `limit_req_zone` por IP y `client_max_body_size 16k` en esa ruta |
| Cierre ordenado | `uvicorn` sin tiempo de gracia | Un despliegue corta las conexiones SSE abiertas | `--timeout-graceful-shutdown 30` |
| Secretos | `.env` local | El `.env` no debe viajar al servidor | Variables de entorno o secretos del servidor (`infra/README.md`) |
| Autenticación | Anónima (ADR-0007) | Cualquiera con acceso a la red podría gastar cuota | Publicar solo detrás de la red/proxy de la DRTC hasta la spec 007 |
| Datos y proveedor | Gemini gratuito: Google puede leer lo enviado | Para personal real: proyecto de pago o proveedor con retención reducida y revisión con Asesoría Jurídica (Ley 29733) | `DRTC_AI_DATA_POLICY_ACCEPTED` obliga a reconocerlo en producción |
| Vectores | Búsqueda exacta (≈ 35 MB; milisegundos) | Si el corpus crece por órdenes de magnitud hará falta un índice aproximado, y `vector` de pgvector solo indexa hasta **2.000 dimensiones** (Gemini da 3.072) | Reducir a 1.536 con `output_dimensionality` o usar `halfvec` (ADR-0005, spec futura) |
| Base de datos | Volumen persistente + `make db-dump` | Respaldos automáticos y restauración probada | `infra/backup/` (R1 de `infra/README.md`) |
| Observabilidad | Un evento estructurado `consultation` por consulta (sin texto) | Métricas y trazas | Spec 009 |

## R18. Lo que se descarta o se aplaza

- Adaptador para la API Responses (R1), puerto `QueryAnalyzer` y reformulación con historial (spec 006), resultado «aclaración» (R2), heurísticas de hermanos en la
  expansión (R6), guardar consultas (decisión del líder), reordenador (spec 004: no se justifica), clasificador LLM previo a la puerta 1 (R7).
