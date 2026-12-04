# Mapa de contextos

## Subdominios

| Contexto | Tipo | Por qué |
|---|---|---|
| `legal_corpus` | **Principal** | Saber qué dice la norma vigente y cómo lo sabemos es el corazón del producto. |
| `retrieval` | **Principal** | La calidad del asistente depende de encontrar la evidencia correcta. |
| `consultation` | **Principal** | Respuestas citadas y abstención: lo que el usuario percibe. |
| `ingestion` | Soporte | Necesario pero no diferencial: convierte PDF en disposiciones revisables. |
| `identity` | Genérico | Autenticación y roles; se integrará con el sistema DRTC existente. |
| `shared_kernel` | — | Bloques compartidos mínimos: `Entity`, `AggregateRoot`, `DomainEvent`, `Actor`, puertos transversales. |

## Relaciones

```mermaid
flowchart LR
  ING[ingestion] -- "cliente/proveedor:<br/>publica disposiciones aprobadas" --> LC[legal_corpus]
  LC -- "lenguaje publicado:<br/>eventos de versión publicada" --> RET[retrieval]
  CON[consultation] -- "capa anticorrupción<br/>(puerto EvidenceRetriever)" --> RET
  CON -- "capa anticorrupción<br/>(puerto EvidenceRetriever: lee unidades)" --> LC
  CON -- "capa anticorrupción<br/>(puerto AnswerGenerator)" --> AI[(OpenAI / Gemini)]
  ID[identity] -- "conformista: Actor del shared kernel" --> SK[shared_kernel]
  ID -. "capa anticorrupción (spec 007)" .-> DRTC[(Sistema DRTC<br/>Habilitación Vehicular)]
```

- **ingestion → legal_corpus (cliente/proveedor):** la ingesta solo publica a través de
  `contexts.legal_corpus.api`; nunca escribe en las tablas del corpus.
- **legal_corpus → retrieval (lenguaje publicado):** el índice es un modelo derivado y
  reconstruible; se actualiza cuando se publica una versión aprobada. Desde la spec 003 `retrieval`
  existe: resuelve **referencias exactas** leyendo el índice de disposiciones únicamente a través de
  `contexts.legal_corpus.api` (puerto `ProvisionDirectory`, capa anticorrupción). Desde la spec 004
  también **busca por contenido**: lee los pasajes vigentes (`ListIndexablePassages`) y las ediciones
  aprobadas (`ListApprovedEditions`) por la misma puerta, construye su propio índice derivado
  (palabras + vectores, `retrieval_*`) y lo reconstruye cuando cambia el texto. `legal_corpus` no sabe
  que ese índice existe.
- **consultation → retrieval y legal_corpus (ACL):** `consultation` define su propio puerto
  `EvidenceRetriever` con sus propios tipos (`RetrievedNode`); el adaptador
  (`infrastructure/retrieval_evidence.py`) busca con `contexts.retrieval.api` (`SearchPassages`) y lee la unidad de
  lectura completa de cada disposición hallada con `contexts.legal_corpus.api` (`GetReadingUnit`). Los IDs de
  evidencia, el presupuesto y la validación son de `consultation`; ni la búsqueda ni el corpus saben que existen.
  Desde la spec 006 `consultation` guarda su propia tabla de votos (`consultation_feedback`), sin texto y sin
  relación con las tablas de los otros contextos.
- **Sistemas externos:** OpenAI, Gemini y el sistema DRTC quedan detrás de adaptadores; cambiar de proveedor
  es configuración (`DRTC_ANSWER_PROVIDER`) y no toca el dominio.

## Reglas técnicas que hacen cumplir el mapa

Definidas en `backend/pyproject.toml` (`[tool.importlinter]`) y verificadas en CI:

1. Capas dentro de cada contexto: `presentation | infrastructure → application → domain`.
2. Dominios sin frameworks; aplicación sin FastAPI/SQLAlchemy/HTTP.
3. Entre contextos solo vía `api.py`.
4. Contextos y shared kernel no dependen de `bootstrap` ni de `entrypoints`.
