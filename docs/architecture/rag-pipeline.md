# Pipeline de recuperación y respuestas citadas (specs 004-005)

**Implementado** (specs 004 y 005). Basado en las §6-7 de la arquitectura de referencia (diferencias: ADR-0010).

```mermaid
flowchart TD
  Q[Pregunta] --> R[Ocultar datos personales]
  R --> E1[Referencia exacta] & E2[Palabras: tsvector español] & E3[Significado: pgvector]
  E1 & E2 & E3 --> F[Referencia primero + fusión RRF, por unidad de lectura]
  F --> P[Paquete de evidencias: unidades completas dentro del presupuesto, solo texto vigente, IDs E1..En del servidor]
  P --> G1{¿Hay base para redactar?}
  G1 -->|no| AB[Abstención con su causa]
  G1 -->|sí| G[Redacción: JSON de esquema estricto]
  G --> C[CitationValidator]
  C -->|respaldada| V[Respuesta con citas validadas y frase de vigencia del servidor]
  C -->|sin respaldo| AB
```

**Seguimiento (spec 006)**: con conversación previa (hasta 3 turnos, del navegador), antes de ocultar y buscar un
`QueryAnalyzer` reescribe la pregunta para que se entienda sola; el dominio la rechaza si no es una pregunta o si agrega
referencias o cifras que nadie escribió, y entonces se buscan la pregunta anterior y la nueva juntas. Desde ahí el flujo
es el de arriba: la redacción recibe la pregunta completa y la evidencia nueva, nunca la conversación ([ADR-0016](adr/0016-follow-ups-and-feedback.md)).

Pendiente: resultado «aclaración» (preguntar antes de responder) y, solo si la evaluación lo justifica, un reordenador.

## Decisiones clave

1. **Recuperación exacta primero.** Si la pregunta nombra una disposición, se recupera por
   identificador antes que por similitud.
2. **Fragmentación jurídica**, no por tamaño fijo: artículo como padre; numeral/literal como hijo; cada
   hijo incluye la ruta del padre ("Ley 27181 › Título I › Art. 2 › lit. e").
3. **Embeddings (OpenAI):** el modelo se elige en la spec 004 por Recall@K. Con pgvector, los índices
   HNSW de `vector` admiten hasta 2000 dimensiones (`halfvec` hasta 4000): si el modelo produce más,
   se reduce con el parámetro de dimensiones o se usa `halfvec`.
4. **Reranker:** solo si la evaluación muestra que mejora la precisión de los primeros pasajes
   (no hay reranker de OpenAI; las opciones se evaluarán en su momento).
5. **Generación estructurada:** el modelo recibe la pregunta (ya sin datos personales) y los pasajes delimitados, y
   devuelve un JSON de **esquema estricto**: `outcome` (`answer` | `insufficient_evidence` | `out_of_scope`), `conclusion`,
   `legal_basis`, `analysis`, `exceptions_and_limits` (afirmaciones con `kind` y citas `{evidence_id, quote}`) y
   `missing_information`.
6. **Validación determinista** en el dominio (`CitationValidator`): identificadores del paquete; frase literal (≥ 6
   palabras, normalizando tipografía) en ESE pasaje; cifras y referencias legales presentes en lo citado; ninguna
   afirmación de vigencia sin edición verificada. Una cita errónea descarta la afirmación entera.
7. **Mostrar solo lo validado** ("validate-then-reveal"): por SSE se envían el progreso y las fuentes
   encontradas; la respuesta aparece cuando está validada.
8. **Prompts versionados** como archivos; cada consulta registra proveedor, modelo, versión de prompt,
   tokens, costo estimado y latencia.
9. **Defensa ante prompt injection:** los pasajes van delimitados como datos; las instrucciones del
   sistema prohíben seguir instrucciones del contenido; la salida se valida contra el esquema.
10. **Línea base de evaluación:** el corpus completo cabe en la ventana de contexto de los modelos
    actuales; ese modo "contexto largo" se usará solo como referencia de evaluación, no en producción
    (costo, latencia, control de vigencia).

## Puertos del contexto `consultation`

```python
class EvidenceRetriever(Protocol):      # capa anticorrupción: usa retrieval.api y legal_corpus.api
    async def retrieve(self, actor: Actor, question: str, *, max_units: int) -> RetrievedEvidence: ...

class AnswerGenerator(Protocol):        # OpenAI y Gemini (un adaptador), demostración, oráculo y adversario
    async def generate(self, request: GenerationRequest) -> Generation: ...
```

Los modelos vienen de la configuración (`DRTC_OPENAI_ANSWER_MODEL`, `DRTC_GEMINI_ANSWER_MODEL`), nunca del código. El
prompt es un archivo versionado (`consultation/infrastructure/prompts/answer.v1.md`). Evaluación: `drtc-consult eval`
([evaluation/README.md](../../evaluation/README.md)).
