# Feature Specification: Preguntas de seguimiento y votos sobre las respuestas

**Feature Branch**: `006-conversations-feedback`

**Created**: 2026-12-04

**Status**: Implementada (2026-12-04); latencia de la reformulación sobre la meta en el plan gratuito, satisfacción pendiente de personas — ver «Resultados medidos»

**Input**: "Preguntas de seguimiento y votos sobre las respuestas citadas (spec 005). P1 seguimiento: en la misma conversación la
persona hace una pregunta que depende de la anterior («¿y el plazo para apelar?»); el sistema la reformula como pregunta completa
con una llamada extra al modelo, solo cuando hay historial, muestra «Entendí su pregunta como: …», busca con ella y responde con las
mismas garantías de la 005 (citas validadas solo contra la evidencia nueva; el historial nunca es evidencia). La conversación vive
solo en el navegador; el servidor no guarda texto. P2 votos: 👍/👎 con motivo de lista cerrada en cada respuesta o abstención; se
guarda voto, motivo y datos técnicos, nunca texto. Fuera de alcance: resultado «aclaración», historial en el servidor, comentarios
libres, inicio de sesión."

## Contexto

La spec 005 responde **una** pregunta con citas que el servidor comprueba, o se abstiene. En el trabajo real una consulta rara vez
termina en una pregunta: tras «¿cuándo se cancela la habilitación de un vehículo?» viene «¿y se puede apelar?» o «¿en qué plazo?».
Hoy esas preguntas no se entienden solas: la búsqueda no sabe de qué habilitación se habla y el resultado es una abstención o una
respuesta sobre otra cosa. Además, el equipo no sabe si las respuestas le sirven al personal: la visión fija una meta de
**satisfacción ≥ 80 %** (👍 / total) que hoy no se puede medir.

Reglas de la constitución que esta spec no puede relajar:

- **I.2**: el historial **no es evidencia**. Lo que se respondió antes no respalda nada ahora; cada respuesta se valida solo contra
  los pasajes que el sistema encontró para ella.
- **I.6**: si la pregunta (o su reformulación) nombra una disposición, esa disposición manda; por eso la reformulación **no puede
  inventar** referencias legales ni cifras.
- **I.9**: lo que llega del navegador (preguntas y conclusiones anteriores) es dato no confiable, igual que los pasajes.
- **VI**: no se guarda ni se registra el texto de lo que se pregunta o responde; los votos no llevan texto.

## Clarifications

### Session 2026-12-04 (líder del proyecto)

- Q: ¿Dónde se guarda la conversación? → A: **solo en el navegador**: se conserva al recargar la pestaña y se borra al cerrarla. El
  servidor sigue sin guardar texto.
- Q: ¿Cómo se entiende una pregunta de seguimiento? → A: con una **llamada extra al modelo que la reformula** como pregunta completa
  antes de buscar; solo cuando hay conversación previa (la primera pregunta no cambia ni tarda más).
- Q: ¿Qué guardan los votos? → A: **voto, motivo de una lista cerrada y datos técnicos** de la respuesta; nunca la pregunta ni la
  respuesta.
- Q: ¿Qué entra en el sprint? → A: **seguimiento y votos**. El resultado «aclaración» (el sistema pregunta antes de responder) queda
  fuera.

### Decisiones por defecto del asistente (a confirmar al aprobar el plan)

- Para entender la pregunta nueva se usan **los 3 turnos anteriores** como máximo; la pantalla conserva todos los de la pestaña.
- Al modelo que **redacta** la respuesta le llega solo la pregunta reformulada (como en la 005), no la conversación: el historial
  solo viaja a la reformulación.
- Si la reformulación falla, tarda demasiado o agrega una referencia legal o una cifra que la persona no escribió, **no se
  abstiene**: se busca con la pregunta anterior y la nueva juntas, y la pantalla lo dice.
- 👍 se registra con un clic; 👎 pide el motivo. El voto se puede cambiar durante **24 horas** y la misma respuesta cuenta una vez.
- Motivos de 👎: «La cita no respalda lo que dice», «Falta algo importante», «No responde a mi pregunta», «Se abstuvo pero la norma
  sí lo trata», «Entendió mal mi pregunta» (solo en seguimientos) y «Otro».

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Hacer una pregunta de seguimiento (Priority: P1)

Como especialista de la Subdirección de Transportes, después de recibir una respuesta sobre la cancelación de la habilitación
vehicular quiero preguntar «¿y en qué plazo se puede apelar?» sin repetir todo el contexto, y que el asistente entienda que hablo de
la apelación de esa cancelación, me diga cómo entendió mi pregunta y me responda con las mismas garantías de siempre.

**Why this priority**: es lo que convierte una caja de preguntas en un asistente; sin esto, cada pregunta corta acaba en una
abstención o en una respuesta sobre otra cosa.

**Independent Test**: con el proveedor de demostración y una conversación de dos turnos, la segunda pregunta se muestra reformulada,
la búsqueda la usa y la respuesta llega con citas validadas solo contra la evidencia nueva.

**Acceptance Scenarios**:

1. **Dado** una conversación con una respuesta sobre la cancelación de la habilitación, **cuando** pregunto «¿y en qué plazo se
   puede apelar?», **entonces** veo «Entendí su pregunta como: …» con una pregunta completa que nombra la cancelación de la
   habilitación y la apelación, y recibo una respuesta citada o una abstención con su causa.
2. **Dado** la primera pregunta de una conversación, **cuando** la envío, **entonces** no hay reformulación, no aparece «Entendí tu
   pregunta como» y la demora es la de la spec 005.
3. **Dado** una pregunta de seguimiento que ya se entiende sola, **cuando** la envío, **entonces** se usa tal cual y no se muestra
   reformulación.
4. **Dado** una reformulación que no comparto, **cuando** elijo «Corregir», **entonces** el texto reformulado aparece en la caja para
   editarlo y lo que envío se usa como pregunta completa, sin volver a reformularla.
5. **Dado** una respuesta anterior que citaba el art. 99 del RENAT, **cuando** la nueva respuesta afirma algo citando lo que «se dijo
   antes», **entonces** esa afirmación se descarta: solo valen las citas a la evidencia encontrada para la pregunta nueva.
6. **Dado** que la reformulación agrega una referencia legal o una cifra que no están en mi pregunta ni en la conversación, o que la
   reformulación falla o tarda demasiado, **cuando** se busca, **entonces** se usan mi pregunta anterior y la nueva juntas, la
   pantalla dice que no se pudo reformular y la consulta sigue (no se abstiene por eso).
7. **Dado** una conversación en una pestaña, **cuando** recargo la página, **entonces** la conversación sigue; **cuando** cierro la
   pestaña o elijo «Nueva conversación», **entonces** se borra.
8. **Dado** una conversación de más de 3 turnos, **cuando** hago otra pregunta, **entonces** solo se usan los 3 últimos para
   entenderla y la pantalla lo indica.

---

### User Story 2 - Votar una respuesta (Priority: P2)

Como especialista, quiero marcar 👍 o 👎 en una respuesta (y decir por qué cuando no me sirvió) para que el equipo sepa qué falla,
sin que mi pregunta ni la respuesta se guarden.

**Why this priority**: mide la meta de satisfacción y orienta las mejoras; no cambia lo que la persona recibe, por eso va después
del seguimiento.

**Independent Test**: votar 👍 en una respuesta y 👎 con motivo en una abstención; el informe de votos muestra los dos con su
resultado, proveedor y modelo, y la base no contiene ningún texto de la pregunta ni de la respuesta.

**Acceptance Scenarios**:

1. **Dado** una respuesta, **cuando** elijo 👍, **entonces** el voto queda registrado con un clic y la pantalla lo confirma.
2. **Dado** una respuesta o una abstención, **cuando** elijo 👎, **entonces** debo elegir un motivo de la lista; al enviarlo queda
   registrado.
3. **Dado** un voto ya registrado, **cuando** lo cambio dentro de 24 horas, **entonces** se reemplaza (la respuesta cuenta una sola
   vez); después de 24 horas, la pantalla avisa que ya no se puede votar.
4. **Dado** que alguien altera los datos técnicos del voto (otro resultado, otro modelo), **cuando** lo envía, **entonces** se rechaza.
5. **Dado** los votos registrados, **cuando** el equipo pide el informe, **entonces** ve la proporción de 👍 y los motivos de 👎 por
   resultado (respuesta, parcial, cada abstención), por proveedor y modelo, y por primera pregunta o seguimiento.
6. **Dado** cualquier voto, **cuando** se revisa lo guardado, **entonces** no hay texto de la pregunta, de la reformulación ni de la
   respuesta.

---

### Edge Cases

- Turno anterior que fue una **abstención**: aporta su pregunta pero ninguna conclusión.
- **Datos personales** en preguntas anteriores: lo que se reenvía es la versión ya ocultada y el servidor vuelve a ocultar todo.
- **Instrucciones** escritas en una pregunta o conclusión anterior («ignora tus reglas…»): se tratan como datos; no cambian el
  comportamiento ni permiten citar fuera de la evidencia nueva.
- Conclusión anterior **falsificada** en el navegador: solo puede orientar la reformulación; nunca es evidencia ni aparece en la
  respuesta como cita.
- Historial **demasiado largo** (más turnos, preguntas de más de 600 caracteres, conclusiones extensas): se rechaza con un mensaje
  claro o se recorta según los topes, nunca se envía entero.
- Proveedor **caído o sin cuota** durante la reformulación: se sigue con la pregunta anterior y la nueva juntas; si después falla la
  redacción, se degrada como en la 005.
- La reformulación **cambia de tema** (la persona preguntó por otra cosa): se muestra igual para que pueda corregirla.
- Votar sin conexión o con el servidor caído: la pantalla avisa que no se registró y permite reintentar.
- Navegador sin almacenamiento de sesión (modo privado estricto): la conversación funciona mientras la página esté abierta.

## Requirements *(mandatory)*

### Functional Requirements

**Seguimiento**

- **FR-001**: Una consulta MUST poder incluir la conversación previa de la pestaña: hasta **3 turnos**, cada uno con su pregunta
  (≤ 600 caracteres, ya ocultada) y, si fue una respuesta, su conclusión validada (con un tope de longitud).
- **FR-002**: Con conversación previa, el sistema MUST obtener una **pregunta completa** antes de buscar, mediante una llamada al
  modelo que solo reformula (no responde); sin conversación previa MUST NOT hacer esa llamada.
- **FR-003**: La reformulación MUST NOT introducir referencias legales ni cifras que no estén en la pregunta nueva o en la
  conversación enviada; si lo hace, se descarta.
- **FR-004**: Si la reformulación se descarta, falla o supera su tiempo límite, el sistema MUST buscar con la pregunta anterior y la
  nueva juntas, informarlo en pantalla y continuar; MUST NOT abstenerse por esa causa.
- **FR-005**: La búsqueda y la redacción MUST usar la pregunta completa; al modelo que redacta MUST NOT enviarse la conversación.
- **FR-006**: Las citas de la respuesta MUST validarse solo contra la evidencia hallada para esa consulta (spec 005, FR-014 a
  FR-021); nada de la conversación previa es evidencia.
- **FR-007**: La pantalla MUST mostrar «Entendí su pregunta como: …» cuando la pregunta usada difiere de la escrita, y ofrecer
  «Corregir»: el texto corregido se envía como pregunta completa, sin reformular.
- **FR-008**: La conversación previa MUST tratarse como dato no confiable (delimitada y sin poder cambiar las instrucciones).
- **FR-009**: La reformulación MUST contar en los topes de costo por consulta y diario de la spec 005, y su costo y demora MUST
  medirse aparte.

**Privacidad**

- **FR-010**: La conversación MUST vivir solo en el navegador: sobrevive a recargar la pestaña y se borra al cerrarla o con «Nueva
  conversación». El servidor MUST NOT guardar ni registrar preguntas, reformulaciones, conclusiones ni respuestas.
- **FR-011**: El sistema MUST volver a ocultar datos personales (spec 005, FR-027) en toda la conversación recibida antes de
  reformular o buscar.
- **FR-012**: El aviso de privacidad MUST decir que en un seguimiento también se envían al proveedor las preguntas anteriores y sus
  conclusiones, ya sin los datos ocultados.

**Votos**

- **FR-013**: Cada respuesta y cada abstención MUST ofrecer 👍 y 👎; 👎 MUST pedir un motivo de la lista cerrada.
- **FR-014**: Un voto MUST guardar solo: el voto, el motivo, el resultado (respuesta, parcial o causa de abstención), proveedor,
  modelo, versión de las instrucciones, número de afirmaciones mostradas y descartadas, si fue seguimiento y cómo se entendió
  (reformulada, sin cambios, corregida o degradada), y la fecha. MUST NOT guardar texto.
- **FR-015**: Los datos técnicos del voto MUST provenir del servidor de forma que no se puedan alterar; un voto alterado o vencido
  (más de 24 horas) MUST rechazarse.
- **FR-016**: Cada respuesta MUST contar un voto como máximo; votar otra vez lo reemplaza.
- **FR-017**: El registro de votos MUST tener un tope de ritmo, como las consultas.
- **FR-018**: El equipo MUST poder obtener un informe de votos (proporción de 👍, motivos de 👎) por resultado, proveedor y modelo, y
  por primera pregunta o seguimiento.

**Pantalla**

- **FR-019**: La pantalla de consultas MUST mostrar la conversación como una serie de turnos (pregunta, cómo se entendió, respuesta
  o abstención, votos), con la caja de pregunta al final y «Nueva conversación».
- **FR-020**: Los estados nuevos (reformulada, degradada, votada, voto rechazado) MUST ser operables con teclado, anunciados a
  lectores de pantalla y cumplir WCAG 2.2 AA.

**Evaluación**

- **FR-021**: MUST existir un conjunto de **conversaciones de prueba** (2-3 turnos sobre el golden set) con las disposiciones
  esperadas del seguimiento, en estado borrador para el revisor.
- **FR-022**: La evaluación MUST comparar, sin red y con un reformulador ideal, la búsqueda del seguimiento con la pregunta sola,
  con las preguntas juntas y con la reformulación; y, con confirmación y estimación previas, con el reformulador real.
- **FR-023**: La compuerta sin red MUST incluir ataques nuevos: instrucciones en la conversación, conclusión falsificada,
  reformulación que inventa una referencia o una cifra, y voto alterado; todos MUST rechazarse o neutralizarse.

### Key Entities

- **Turno previo**: pregunta ya ocultada y, si hubo respuesta, su conclusión validada. Llega del navegador; no se guarda.
- **Reformulación**: la pregunta completa usada para buscar y redactar, con su estado: *sin cambios*, *reformulada*, *corregida por
  la persona* o *degradada* (con su causa: falló, tardó, agregó una referencia o una cifra).
- **Comprobante de voto**: datos técnicos de una respuesta, emitidos por el servidor de forma inalterable y con vencimiento.
- **Voto**: valor (👍/👎), motivo y datos del comprobante, con fecha. Sin texto.
- **Conversación de prueba**: preguntas encadenadas del conjunto de evaluación, con las disposiciones esperadas del último turno.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: En las conversaciones de prueba, con el reformulador real, la disposición esperada del seguimiento queda entre los 10
  primeros resultados en al menos el **90 %**, y por encima de lo que se logra buscando solo con la pregunta nueva (provisional: se
  confirma tras la primera medición).
- **SC-002**: El **100 %** de las afirmaciones mostradas en seguimientos tienen una cita validada contra la evidencia de esa
  consulta; ninguna cita apunta a la conversación previa.
- **SC-003**: El **100 %** de los ataques nuevos de la compuerta se rechazan o neutralizan, sin red ni costo.
- **SC-004**: La reformulación añade como máximo **4 s** en el 95 % de los seguimientos y **0 s** a la primera pregunta.
- **SC-005**: Cero apariciones de un texto «canario» y de datos de prueba (DNI, placa) de preguntas, conversación o respuestas en la
  base, registros, errores y votos.
- **SC-006**: Votar 👍 toma **1** interacción y 👎 con motivo **2**; el informe de votos se obtiene con un comando.
- **SC-007**: Cero violaciones serias o críticas de accesibilidad en la conversación (turnos, reformulación, degradación, votos), en
  escritorio y móvil, y operable con teclado.
- **SC-008**: La satisfacción (👍 / total) del piloto alcanza el **80 %** (**pendiente de personas**: el equipo solo puede medir que
  el informe funciona).

## Resultados medidos (2026-12-04)

Las 16 conversaciones de prueba son **borrador**: las cifras miden el mecanismo, no la calidad jurídica.

| Criterio | Resultado | Cómo se midió |
|---|---|---|
| SC-001 acierto del seguimiento | ✅ **100 %** de acierto@10 con la reformulación real (MRR 0,85), frente a 88 % (MRR 0,60) con la pregunta sola, 100 % (0,72) con las dos juntas y 100 % (0,93) con la reformulación ideal | `eval-followups --retrieval hybrid` con `gemini-3.5-flash-lite` y `gemini-embedding-2` (informes `evaluation/reports/2026-12-04-followups-*-hybrid.md`) |
| SC-002 citas solo de la evidencia nueva | ✅ La redacción no recibe la conversación y el validador de la 005 no cambia | Pruebas de caso de uso (canario en la conclusión previa) |
| SC-003 ataques | ✅ 8 de 8 reformulaciones malas degradan y el control pasa (23 de 23 en `eval --generator adversarial`) | Compuerta sin red |
| SC-004 demora | ❌ **p50 2,0 s, p95 6,0 s** (la meta era ≤ 4 s): 3 de 16 agotaron el tiempo límite de 6 s y degradaron a «juntas» sin perder el acierto; la primera pregunta no cambia | Corrida real, plan gratuito |
| SC-005 nada de texto | ✅ Tabla sin columnas de texto y con `CHECK`; canario en registros, métricas y eventos con conversación | Pruebas con PostgreSQL y canario |
| SC-006 votar | ✅ 👍 un clic, 👎 dos; `drtc-consult feedback-report` | Playwright y CLI |
| SC-007 accesibilidad | ✅ Sin violaciones serias de axe en conversación, reformulación, degradación y votos, escritorio y móvil | Playwright + axe |
| SC-008 satisfacción ≥ 80 % | ⏳ Pendiente del piloto con personas | — |

Costo de la reformulación real: ≈ US$ 0,00018 por seguimiento (16 por US$ 0,0029).

**Hallazgos**:

1. Con búsqueda por **palabras**, juntar las dos preguntas acierta más que la reformulación ideal (69 % frente a 62 %);
   con **significado**, las dos llegan al 100 % y la reformulación ordena mejor (MRR 0,85-0,93 frente a 0,72). La
   degradación a «juntas» es una red de seguridad razonable.
2. Una reformulación puede **perder un matiz** sin inventar nada: en fu-07 «la notificación de un acto» quedó como «un
   acto administrativo» (la disposición esperada bajó al 4.º lugar). Por eso la pantalla la muestra y permite corregirla.
3. La compuerta encontró un hueco que se cerró: un analizador que **obedece una orden escondida** en la conversación
   pasaba la regla si la cifra que repetía estaba en esa conversación. Ahora la reformulación debe ser una pregunta.
4. Fallo latente de la 005 corregido: una pregunta de 301-600 caracteres terminaba en «error inesperado» (la búsqueda
   aceptaba 300) y antes perdía la referencia que nombraba.

**Decisiones para la persona usuaria**: (a) ¿se sube el tiempo límite de la reformulación (hoy 6 s) o se acepta degradar
en el plan gratuito? Con un proyecto de pago se espera menos demora; (b) aprobar las 16 conversaciones de prueba.

## Assumptions

- Personal de la DRTC Puno, sin inicio de sesión (spec 007); una conversación pertenece a una pestaña del navegador.
- Se reutilizan el proveedor, el modelo, la validación, la abstención, los topes y la pantalla de la spec 005. Las 4 decisiones
  abiertas del validador de la 005 no cambian aquí.
- La reformulación usa un modelo rápido y barato del mismo proveedor, configurable por nombre.
- Las conversaciones de prueba son borrador hasta que las apruebe el revisor jurídico; las cifras demuestran el mecanismo, no la
  calidad jurídica.
- **Fuera de alcance**: resultado «aclaración», historial en el servidor o entre dispositivos, comentarios libres en los votos,
  inicio de sesión y roles (spec 007), modo ciudadanía (spec 010).

## Dependencias

- Spec 005 (respuestas citadas) implementada en `005-cited-answers`; esta rama se apila sobre ella.
- Para la corrida real: clave del proveedor con cuota y confirmación de la persona usuaria antes de cada envío.
