# Specification Quality Checklist: Respuestas con citas validadas por el servidor

**Purpose**: Validar que la especificación está completa y es de buena calidad antes de planificar
**Created**: 2026-11-20
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No hay detalles de implementación (lenguajes, frameworks, APIs): las rutas, el adaptador de IA, el esquema y el protocolo de transmisión quedan para `plan.md` y `contracts/`. Se nombran Gemini y OpenAI porque son una **decisión de producto** del líder, no de implementación.
- [x] Enfocada en el valor para el usuario y en la necesidad del negocio (responder con respaldo comprobable, abstenerse, privacidad, gasto)
- [x] Escrita para personas no técnicas: los términos técnicos (huella, validación) se explican en la propia spec
- [x] Todas las secciones obligatorias están completas

## Requirement Completeness

- [x] No quedan marcadores [NEEDS CLARIFICATION]: las decisiones abiertas se resolvieron con el líder (sección Clarifications) o se documentan como decisiones por defecto a confirmar al aprobar el plan
- [x] Los requisitos son comprobables y no ambiguos (FR-001 a FR-044, cada uno con un escenario de la sección de historias)
- [x] Los criterios de éxito son medibles (SC-001 a SC-012)
- [x] Los criterios de éxito no dependen de la tecnología (se expresan en porcentajes, segundos y dólares, no en componentes)
- [x] Todos los escenarios de aceptación están definidos (6 historias: 8 + 9 + 7 + 5 + 8 + 7 escenarios)
- [x] Los casos límite están identificados (11)
- [x] El alcance está claramente acotado (sección «Fuera de alcance»: seguimiento, historial, login, ciudadanía, guardar consultas…)
- [x] Las dependencias y supuestos están identificados

## Feature Readiness

- [x] Todos los requisitos funcionales tienen criterios de aceptación claros
- [x] Las historias de usuario cubren los flujos principales (respuesta citada, validación, abstención, avance, privacidad y gasto, evaluación)
- [x] La función cumple los resultados medibles definidos en los criterios de éxito
- [x] No se filtran detalles de implementación a la especificación

## Notes

- **Umbrales provisionales**: SC-004 (abstención correcta ≥ 90 %, falsa abstención ≤ 10 %) y SC-005 (soporte en contexto ≥ 90 %) se confirman o ajustan tras la primera medición real, como se hizo con SC-003 de la spec 004.
- **Pendiente de personas**: SC-012 no la puede medir el equipo (prueba con el personal y revisión del revisor jurídico).
- **Dependencia externa con fecha**: la calibración del umbral de abstención previo a la redacción necesita revectorizar el corpus (≈ 3 días con el plan gratuito de Google); mientras tanto el umbral solo observa (FR-022).
- **Límite documentado**: el control numérico (FR-017) solo cubre cifras escritas con dígitos; la frase literal queda siempre junto a la paráfrasis.
- Listo para `/speckit-clarify` (opcional: no quedan ambigüedades críticas) y `/speckit-plan`.
