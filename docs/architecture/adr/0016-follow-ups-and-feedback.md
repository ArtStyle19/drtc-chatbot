# 0016. Preguntas de seguimiento por reformulación y votos sin texto

- Estado: aceptada (2026-12-04, con la corrida real; ver «Resultados medidos»)
- Fecha: 2026-12-04
- Decisores: líder del proyecto (spec 006)

## Contexto y problema

La spec 005 responde una pregunta sola (ADR-0015). Una pregunta de seguimiento («¿y se puede apelar?») no se entiende sin la
anterior, y el equipo no puede medir si las respuestas sirven (meta de la visión: 80 % de 👍). Había que decidir dónde vive la
conversación, cómo se entiende un seguimiento sin debilitar las citas, y qué se guarda de un voto, sin romper la regla de no guardar
texto (ADR-0015, decisión 4).

## Opciones consideradas

- Conversación **en el servidor** (sesión anónima con caducidad) frente a **solo en el navegador**.
- Entender el seguimiento **sin llamada extra** (buscar con las preguntas juntas; el modelo recibe la conversación) frente a **una
  llamada de reformulación** antes de buscar.
- Votos **con comentario libre** frente a **voto y motivo de lista cerrada**; atar el voto a una consulta **guardada** frente a un
  **comprobante firmado**.

## Decisión

1. **La conversación vive en el navegador** (`sessionStorage`) y solo con texto que el servidor ya ocultó. Cada consulta trae hasta
   3 turnos (pregunta usada y conclusión validada); el servidor la limpia, la vuelve a ocultar y la trata como dato no confiable.
2. **Reformulación con `QueryAnalyzer`**, solo si hay conversación: un modelo rápido reescribe la pregunta para que se entienda sola.
   Una regla de dominio rechaza la reformulación si agrega referencias legales o cifras que nadie escribió; si la rechaza, falla o
   tarda, se busca con la pregunta anterior y la nueva juntas, **sin abstenerse**. La pantalla muestra cómo se entendió y permite
   corregirlo.
3. **La redacción no recibe la conversación**: recibe la pregunta completa y la evidencia nueva; el validador de la 005 no cambia.
   El historial nunca es evidencia.
4. **Votos sin texto**: voto, motivo de lista cerrada y datos técnicos, atados a un **comprobante HMAC** que el servidor emite con
   cada resultado (vence a las 24 h). Así no se guarda nada al responder y los datos técnicos no se pueden alterar. Tabla
   `consultation_feedback`; votar otra vez reemplaza.

## Consecuencias

- (+) Las garantías de la 005 siguen intactas: la reformulación solo cambia **qué se busca**.
- (+) Nada de lo que la persona escribe queda en el servidor; un voto es un puñado de códigos.
- (−) Una llamada más al proveedor por seguimiento (costo y demora medidos aparte) y la conversación previa también viaja a él.
- (−) La conversación se pierde al cerrar la pestaña y no pasa entre dispositivos (decisión consciente).
- (−) El secreto del comprobante debe ser el mismo en todas las réplicas; sin secreto fijo, un reinicio invalida los votos pendientes.

## Resultados medidos

Detalle en la [spec 006, «Resultados medidos»](../../../specs/006-conversations-feedback/spec.md).

- Acierto@10 del seguimiento con la reformulación real: 100 % (MRR 0,85) frente a 88 % con la pregunta sola; costo
  ≈ US$ 0,0002 por seguimiento.
- **Demora p95 de 6 s** en el plan gratuito (meta 4 s): 3 de 16 degradaron por tiempo, sin perder el acierto.
- 8 ataques a la reformulación rechazados; la regla «debe ser una pregunta» se añadió por un hueco que halló la compuerta.
