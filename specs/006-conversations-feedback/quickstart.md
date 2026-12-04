# Quickstart: preguntas de seguimiento y votos

Requisitos: los de la [spec 005](../005-cited-answers/quickstart.md) (base de desarrollo con el corpus ingerido e indexado).

## Sin red ni costo

```bash
make migrate                                   # crea consultation_feedback
DRTC_ANSWER_PROVIDER=fake make dev-backend     # en otra terminal: make dev-frontend
```

1. En http://localhost:4200/consultas pregunte «¿Cuándo se cancela la habilitación vehicular?».
2. Luego «¿y se puede apelar?»: aparece «Entendí tu pregunta como: …» (analizador de demostración) y una respuesta citada.
3. «Corregir» copia ese texto a la caja; edítelo y envíelo: no se vuelve a reformular.
4. Recargue la página: la conversación sigue. «Nueva conversación» la borra; cerrar la pestaña también.
5. Vote 👍 en una respuesta y 👎 («Entendió mal mi pregunta») en el seguimiento.
6. `cd backend && uv run drtc-consult feedback-report`: dos votos, 50 % de 👍, sin ningún texto.

Compuertas:

```bash
cd backend
uv run drtc-consult eval-followups --analyzer oracle --retrieval lexical --check-baseline
uv run drtc-consult eval-followups --analyzer combined --retrieval lexical
uv run drtc-consult eval --generator adversarial       # incluye los ataques nuevos
```

## Con el proveedor real (cuesta y envía texto a Google: pide confirmación)

```bash
cd backend
DRTC_ANSWER_PROVIDER=gemini uv run drtc-consult eval-followups --analyzer real --retrieval hybrid --report
```

Resultado esperado: acierto@10 del seguimiento ≥ 90 % y por encima de `--analyzer none`; demora añadida p95 ≤ 4 s.
