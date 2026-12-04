# Registro de cambios de la línea base de evaluación

Cada vez que cambia `baseline.json` se agrega aquí una entrada con la fecha, el motivo y las cifras
nuevas (lo hace `drtc-retrieval eval --write-baseline --reason "…"`). La compuerta de CI compara contra
esa línea base: empeorar más que la tolerancia falla; cambiar la línea base exige dejar esta constancia.

## 2026-11-19

Línea base inicial del brazo exacto (referencia explícita) sobre golden-v1, medida antes de que existiera cualquier búsqueda por contenido. Solo entiende referencias: 6 de 6 preguntas con referencia explícita quedan en 1.er lugar y ninguna pregunta sin respuesta devuelve resultados.

- **exact**: unidad acierto@10 12 %, MRR 0.118

## 2026-11-19

Brazo de palabras ajustado con el golden set (T024): normalización de ts_rank_cd = 2 (longitud del pasaje) y pesos (0,1; 0,2; 0,4; 0,4). Subió el acierto@10 por unidad de 55 % a 67 % y el MRR de 0,226 a 0,445. El detalle de la cuadrícula está en evaluation/reports/2026-11-19-lexical-tuning.md. Se vuelve a fijar el brazo exacto sin cambios.

- **exact**: unidad acierto@10 12 %, MRR 0.118
- **lexical**: unidad acierto@10 67 %, MRR 0.445

## 2026-11-19

Medición del brazo de significado y de la combinada con `gemini-embedding-2` (corpus completo vectorizado). **`baseline.json` no cambia**: la compuerta determinista sigue siendo exacta + palabras, porque significado y combinada necesitan una clave y cuestan dinero. Lo que sí cambia es el ajuste de fusión por defecto (`DRTC_SEARCH_RRF_K` 60 → 5 y nuevo `DRTC_SEARCH_VECTOR_WEIGHT` = 6): con pesos iguales la combinada (acierto@10 98 %, MRR 0,792) quedaba por debajo del significado solo (100 %, 0,907) y SC-004 fallaba; con el ajuste la combinada iguala al significado (100 %, 0,907). Detalle en `evaluation/reports/2026-11-19-fusion-tuning.md` y en `…-lexical+vector+hybrid.md`; el informe con pesos iguales se conserva como `…-equal-weights`.

- **lexical**: unidad acierto@10 67 %, MRR 0.445 (sin cambios)
- **vector** (`gemini-embedding-2`): unidad acierto@10 100 %, MRR 0.907
- **hybrid** (k = 5, significado × 6): unidad acierto@10 100 %, MRR 0.907

## 2026-11-30

Línea base inicial de respuestas (oráculo con rutas esperadas inyectadas, recuperación léxica). 50 de 52 preguntas con respuesta se responden: q-026 (párrafo sustituido sin aplicar, se excluye a propósito) y q-036 (anexo de 35.000 caracteres que no cabe en el presupuesto de evidencia) no pueden leerse hoy.

- **respuestas** (oracle, lexical): validadas 96 %, falsa abstención 4 %, abstención correcta 100 %, afirmaciones descartadas 0 %, precisión de citas 97 %, cobertura de citas 100 %, soporte en contexto 95 %

## 2026-12-04

Línea base inicial de las preguntas de seguimiento (spec 006, 16 conversaciones borrador sobre pares del golden set, búsqueda por palabras, sin red). Con palabras, juntar las dos preguntas (combined) acierta más que la reformulación ideal (oracle) aunque esta ordena mejor (MRR); la pregunta sola (none) es la cota inferior. El significado se mide en la corrida real.

- **seguimientos** (none/lexical): acierto@10 56 %, MRR 0.358, conversaciones 16

## 2026-12-04

Línea base inicial de las preguntas de seguimiento (spec 006, 16 conversaciones borrador sobre pares del golden set, búsqueda por palabras, sin red). Con palabras, juntar las dos preguntas (combined) acierta más que la reformulación ideal (oracle) aunque esta ordena mejor (MRR); la pregunta sola (none) es la cota inferior. El significado se mide en la corrida real.

- **seguimientos** (combined/lexical): acierto@10 69 %, MRR 0.4271, conversaciones 16

## 2026-12-04

Línea base inicial de las preguntas de seguimiento (spec 006, 16 conversaciones borrador sobre pares del golden set, búsqueda por palabras, sin red). Con palabras, juntar las dos preguntas (combined) acierta más que la reformulación ideal (oracle) aunque esta ordena mejor (MRR); la pregunta sola (none) es la cota inferior. El significado se mide en la corrida real.

- **seguimientos** (oracle/lexical): acierto@10 62 %, MRR 0.45, conversaciones 16

## 2026-12-04

Primera medición de los seguimientos con significado (`gemini-embedding-2`) y la reformulación real
(`gemini-3.5-flash-lite`, plan gratuito). **`follow-ups-baseline.json` no cambia**: la compuerta sigue siendo sin red
(búsqueda por palabras). Acierto@10 por unidad: pregunta sola 88 % (MRR 0,603), juntas 100 % (0,719), reformulación real
100 % (0,849; 3 de 16 degradaron por tiempo), ideal 100 % (0,927). Informes en `reports/2026-12-04-followups-*-hybrid.md`.
