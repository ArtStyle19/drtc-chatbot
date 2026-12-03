# Guía de validación — spec 005

Cómo comprobar, de punta a punta, que las respuestas con citas validadas funcionan. Cada escenario dice **desde qué etapa** se puede ejecutar
(S0…S7 del [plan](plan.md)). Detalle de rutas y CLI en [contracts/](contracts/README.md); entidades en [data-model.md](data-model.md).

## Requisitos previos

```bash
cp .env.example .env            # una vez; las claves van SOLO en .env (nunca en el código, la línea de comandos ni el chat)
make dev-db                     # PostgreSQL + pgvector PERSISTENTE (volumen) en 127.0.0.1:5433
make migrate && make ingest && make index
export DRTC_DATABASE_URL=postgresql+psycopg://drtc:drtc@127.0.0.1:5433/drtc_chatbot
```

- Para **significado** real hacen falta los vectores: `make embed` (reanudable; el plan gratuito de Gemini permite ≈ 1.000 textos al día por proyecto). Antes de revectorizar,
  `make db-restore` si hay una copia (`make db-dump` la hace).
- Para **respuestas reales**: `DRTC_ANSWER_PROVIDER=gemini` (o `openai`) y la clave correspondiente en `.env`. **Con Gemini gratuito, solo preguntas de prueba.**
- Sin proveedor (`none`) la pantalla responde «solo fuentes» con aviso: es el comportamiento esperado, no un error.

## 1. Compuerta determinista, sin red ni costo (desde S3)

```bash
cd backend
uv run drtc-consult eval --generator oracle --retrieval lexical --check-baseline
uv run drtc-consult eval --generator adversarial
```

**Esperado**: el oráculo valida el **100 %** de sus afirmaciones; la tabla de ataques se rechaza al **100 %** (id inventado, cita alterada, número cambiado, afirmación de vigencia,
orden escondida en un pasaje, JSON truncado, rechazo del modelo, cita de otra norma, frase corta, texto del historial); «Sin empeoramientos respecto de la línea base».

## 2. Una pregunta con el proveedor de demostración (desde S2)

```bash
DRTC_ANSWER_PROVIDER=fake uv run drtc-consult ask "¿Cuándo se cancela o suspende la habilitación de un vehículo?" --json | jq '.outcome, .answer.sections.conclusion[0], .sources[0].citation'
```

**Esperado**: `"answer"`; una afirmación de la conclusión con su cita textual; la cita del servidor («D.S. N.° 017-2009-MTC, art. 70…»); `generator.demo = true`.

## 3. Abstención por cada causa (desde S2/S4)

| Cómo provocarla | Resultado esperado |
|---|---|
| `drtc-consult ask "¿Cuánto es el impuesto a la renta de una empresa de transporte?"` | `abstention.reason = out_of_scope`, sin fuentes |
| Apagar el significado (`DRTC_EMBEDDING_PROVIDER=none`) | `search_degraded`, fuentes `related`, sin redactar |
| `DRTC_ANSWER_PROVIDER=none` | `provider_failed`, fuentes `related` |
| Generador adversarial en la conclusión | `unsupported_claims` |
| Pregunta de 601 caracteres | `422 question_invalid` sin eco del texto |

## 4. Privacidad: el canario (desde S2)

```bash
curl -s localhost:8000/api/v1/consultations -H 'content-type: application/json' \
  -d '{"question":"Mi DNI 45678912 y la placa ABC-123: ¿cuándo se cancela la habilitación?"}' | jq '.redactions'
grep -c "45678912\|ABC-123" <log de la API>        # esperado: 0
```

**Esperado**: `[{"kind":"dni","count":1},{"kind":"plate","count":1}]`; **0** apariciones en registros, errores y cuerpos 422; la prueba automática repite esto en cada ruta de error.

## 5. Avance por etapas (desde S5)

```bash
curl -N -s localhost:8000/api/v1/consultations/stream -H 'content-type: application/json' \
  -d '{"question":"¿Hasta qué antigüedad puede un vehículo prestar servicio de transporte?"}'
```

**Esperado**: eventos `stage` (`redacting`, `searching`, `reading`, `drafting`, `validating`), `sources` **antes** de `drafting`, y al final **un solo** `answer` o `abstention`. Cortar el `curl`
a mitad cancela el trabajo (el registro muestra la cancelación y ninguna llamada al proveedor queda abierta).

## 6. Pantalla (desde S6)

```bash
make dev-backend   # API en :8000 (DRTC_ANSWER_PROVIDER=fake para probar sin clave)
make dev-frontend  # http://localhost:4200/consultas
```

1. Escribir «¿Cuándo se cancela o suspende la habilitación de un vehículo?» → etapas en vivo, fuentes primero, dictamen al final con **citas completas** (nunca «E1»), frase de vigencia
   del sistema («No verificado»), «Copiar cita», y cada cita **abre el lector en el pasaje exacto**.
2. Una pregunta tributaria → abstención clara, sin fuentes como respaldo.
3. Con la API detenida → error con «Reintentar».
4. Teclado: el foco llega al encabezado del resultado; el lector de pantalla anuncia solo los cambios de etapa.

```bash
cd frontend && npm run lint && npm run format:check && npm run test:ci && npm run build && npx playwright test
npx playwright test e2e/consultation.spec.ts                  # simulado, con capturas reales
```

**Contra un backend real** (base de pruebas desechable, sin red; comprueba que las etapas llegan una a una):

```bash
make test-db && export DRTC_TEST_DATABASE_URL=…            # lo que imprime make test-db
cd backend && uv run python -m tests.support.demo_server --port 8000 --delay 3   # 8010 + proxy propio si el 8000 está ocupado
cd frontend && E2E_REAL_API=1 npx playwright test e2e/consultation.spec.ts
```

Si cambia el contrato de los eventos, regenerar las capturas: `cd backend && uv run python -m tests.support.capture_streams`.

## 7. Corrida real y revisión jurídica (desde S4 y S7)

```bash
cd backend
uv run drtc-consult eval --dataset ../evaluation/datasets/golden-v1.jsonl --generator real --retrieval hybrid --limit 10   # primero 10, con estimación y aviso de datos
```

**Esperado**: muestra tokens y costo estimados y el **aviso de datos** del proveedor y pide confirmación (sin `--yes` en una terminal no interactiva no envía nada); al terminar anota el costo real
y escribe `evaluation/reports/<fecha>-answers.md`, la **hoja del revisor**. El revisor jurídico la lee: SC-012.

## 8. Verificación completa (S7)

```bash
make check && make e2e
cd backend && uv run drtc-retrieval eval --modes exact,lexical --check-baseline    # la recuperación no se movió
```

**Criterio**: SC-001…SC-011 de la [spec](spec.md) cumplidos o con su medición registrada; SC-012 queda pendiente de personas y del revisor.
