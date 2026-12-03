# 0015. Respuestas con citas validadas por el servidor, o abstención

- Estado: aceptada (2026-12-03, con la corrida real completa y la calibración; ver «Resultados medidos»)
- Fecha: 2026-12-03
- Decisores: líder del proyecto (spec 005)

## Contexto y problema

La búsqueda (ADR-0014) encuentra disposiciones; falta **responder** a una pregunta. En un contexto jurídico el
riesgo no es que falte una respuesta, sino que aparezca una **plausible y falsa**: un artículo inventado, una cita
que no dice eso, un plazo cambiado o un texto no verificado presentado como vigente (constitución I.1, I.2, I.7,
I.9 y VI). Había que decidir quién construye las citas, qué se hace cuando algo no cuadra, con qué proveedores y
qué se guarda.

## Opciones consideradas

- **Confiar en el modelo** (prompt estricto) frente a **validar en el servidor** cada afirmación antes de mostrarla.
- **Transmitir la respuesta palabra por palabra** frente a **validar y luego revelar** (por etapas).
- **Un adaptador por proveedor / API Responses** frente a **un adaptador de Chat Completions** para OpenAI y Gemini.
- **Guardar preguntas y respuestas** (historial, auditoría) frente a **solo métricas**.
- **Topes con un almacén compartido** frente a **topes en memoria** (sin infraestructura nueva).

## Decisión

1. **El modelo propone, el servidor decide.** El servidor asigna los identificadores de evidencia (`E1…En`) y redacta
   las citas; el modelo devuelve un JSON de **esquema estricto** y un validador de dominio, sin red, comprueba: el
   identificador existe; la frase citada es **literal** en ESE pasaje (≥ 6 palabras); toda cifra y toda referencia
   legal de la afirmación aparece en lo que cita; no se afirma vigencia de una edición no verificada. Una cita errónea
   **descarta la afirmación entera**; si cae la conclusión o el fundamento, no hay respuesta.
2. **Abstención en tres puertas y con cinco causas**: antes de redactar (sin evidencia, significado degradado, o
   similitud baja una vez calibrada, **por modelo de embeddings**), lo que declare el modelo, y lo que sobreviva a la
   validación. Cada causa tiene su texto; solo la búsqueda degradada y el fallo del proveedor muestran lo hallado, como
   «relacionado», nunca como respaldo.
3. **Los documentos son datos.** Los pasajes van delimitados y escapados; las instrucciones que contengan no se
   obedecen y, si el modelo las obedeciera, el validador rechaza el resultado.
4. **Privacidad primero.** DNI, RUC, teléfonos, correos y placas se ocultan **antes** de buscar y de redactar; los
   nombres no se pueden ocultar y la pantalla lo dice. **No se guarda ni se registra** el texto: solo métricas
   (códigos y números, con una lista cerrada de campos).
5. **Un solo adaptador** (`ChatCompletionsAnswerGenerator`) para OpenAI y para el punto compatible de Gemini, con las
   diferencias en una tabla. El proveedor se elige de forma **explícita** (`DRTC_ANSWER_PROVIDER`; tener una clave no
   basta); el modelo se fija por nombre. Todo fallo es un mensaje fijo, sin la excepción del SDK en la cadena.
6. **Validar y luego revelar**: por SSE se envían las etapas y las fuentes halladas; la respuesta aparece completa y
   ya validada. Cerrar la conexión cancela la llamada al proveedor.
7. **Evaluación primero** (como en 0014): una compuerta sin red (generador ideal y 13 ataques con nombre) y una línea
   base propia (`evaluation/answers-baseline.json`); las corridas reales se confirman a mano y cada una muestra
   estimación y aviso de datos.
8. **Redes de seguridad en memoria** (concurrencia, ritmo, tope por pregunta y diario), sin infraestructura nueva.

## Consecuencias

- (+) Ninguna afirmación llega a la pantalla sin una cita comprobada contra el texto; la exactitud de las citas no
  depende de la «buena conducta» del modelo.
- (+) Cambiar de proveedor es configuración; las pruebas y la CI no necesitan claves ni red.
- (−) La validación comprueba **fidelidad al texto**, no que la interpretación sea correcta: una paráfrasis puede
  estar mal razonada con una cita verdadera. Por eso la cita literal va junto a cada afirmación y la herramienta se
  declara orientativa. El anclaje de cifras solo cubre las escritas con dígitos.
- (−) Estricto significa que a veces se abstiene habiendo respuesta (la tasa de falsa abstención se mide).
- (−) Los topes son **por proceso** (con varias réplicas, el tope real es la suma): ver
  [production-notes](../../operations/production-notes.md).
- (−) Sin historial: cada pregunta se responde sola (las de seguimiento son la spec 006).

## Resultados medidos

Detalle y criterio por criterio: [spec 005, «Resultados medidos»](../../../specs/005-cited-answers/spec.md).

- Sin red: 13 de 13 ataques rechazados y el control pasa; generador ideal sin afirmaciones descartadas (50 de 52
  preguntas se pueden leer; q-026 y q-036 no, por el corpus).
- Corrida real (`gemini-3.5-flash-lite`, plan gratuito, híbrida): 47 de 52 respondidas, 9 de 9 abstenciones correctas,
  4 % de afirmaciones descartadas, ≈ US$ 0,003 por consulta. **Latencia p95 de 21 s**: no cumple los 15 s en el plan
  gratuito. `gemini-3.8-flash` no respondió (503/429).
- La validación hizo su trabajo (rechazó una cita con un verbo cambiado) y mostró dos asperezas: viñetas de menos de 6
  palabras y citas sin tildes (decisiones abiertas en la spec).
- La similitud **no separa** con margen las preguntas sin respuesta: la puerta 1 queda observando (0,68).
- Las 61 preguntas siguen en borrador: estas cifras demuestran el mecanismo, **no la calidad jurídica**.
