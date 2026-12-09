# Notas para producción

Prioridad decidida: **que funcione bien en local**. Aquí queda lo que no es adecuado para producción tal como está,
con el camino propuesto. Nada de esto se ha construido todavía. Detalle y origen: `specs/005-cited-answers/research.md`
(R19) y [infra/README.md](../../infra/README.md).

## Antes de abrirlo a más gente (bloqueantes)

| Tema | Situación hoy | Qué hacer |
|---|---|---|
| **Autenticación** | Anónima (ADR-0007): cualquiera en la red puede gastar cuota | Publicar solo detrás de la red o el proxy de la DRTC hasta la spec 007 |
| **Datos hacia el proveedor** | Plan gratuito de Gemini: Google puede usar y **leer** lo enviado | Proyecto de pago o proveedor con retención reducida, y revisión de Asesoría Jurídica (Ley N.° 29733, transferencia al extranjero). `DRTC_AI_DATA_POLICY_ACCEPTED=true` obliga a reconocerlo en producción |
| **Nombres de personas** | No se pueden ocultar automáticamente | Instrucción al personal; el aviso ya está en la pantalla |
| **Corpus sin verificar** | Todo es `unverified`: nada se presenta como vigente | Verificación contra la fuente oficial (SPIKE-01) y aprobación del revisor |
| **nginx sin límites** | Ni de peticiones ni de tamaño de cuerpo en `/api/v1/consultations` | `limit_req_zone` por IP y `client_max_body_size 16k` en esa ruta |
| **Secretos** | `.env` local (con claves antiguas comentadas) | Revocar las claves que ya no se usan; en el servidor, secretos del entorno, nunca el `.env` de desarrollo |

## Escala y disponibilidad

| Tema | Situación hoy | Camino |
|---|---|---|
| Topes de gasto y de peticiones | En **memoria, por proceso**: con N réplicas el tope real es N veces mayor | Tope de gasto en el proyecto del proveedor y `limit_req` en nginx; un almacén compartido sería otra spec |
| Tope diario con concurrencia | El gasto se anota **al terminar** cada consulta: las que están en curso pueden superar el tope por el máximo de simultáneas (4) × costo por consulta | Reservar el peor caso al admitir, si el margen importa |
| Proveedor caído | Cada consulta espera su tiempo límite y degrada a «solo fuentes» | Cortacircuitos (tras K fallos, degradar de inmediato) y proveedor alterno detrás del mismo puerto |
| Latencia | Medido en el plan gratuito: p50 9,6 s, **p95 21 s** (la meta es 15 s); la búsqueda del vector puede pasar de 3 s | Proyecto de pago; medir de nuevo. La consulta espera el vector 8 s (`DRTC_ANSWER_SEARCH_TIMEOUT_SECONDS`) |
| Plan gratuito saturado | `gemini-3.8-flash` respondió 503/429; `flash-lite` tuvo 3 saturaciones en 61 | Proyecto de pago; el modelo se cambia con `DRTC_GEMINI_ANSWER_MODEL` |
| Réplicas | La aplicación no guarda estado de consulta: escala en horizontal (los topes no) | Varias réplicas detrás del proxy |
| Comprobantes de voto | Sin `DRTC_FEEDBACK_SECRET`, cada proceso firma con un secreto propio y aleatorio (solo local) | En staging/producción es obligatorio: el **mismo** en todas las réplicas, en los secretos del entorno; rotarlo invalida los votos pendientes (24 h) |
| Votos | Tope de ritmo en memoria por proceso; la tabla crece sin límite | `limit_req` en `/api/v1/consultations/feedback`; política de retención cuando la haya |
| Seguimientos | Cada uno hace una llamada más (modelo rápido), con su propio tiempo límite (6 s) | Medir la demora añadida con usuarios reales; si molesta, bajar el tiempo límite (degrada a «preguntas juntas») |
| Conexiones a la base | Pool por defecto; ninguna sesión queda abierta durante la llamada al modelo | `pool_size` configurable cuando haya carga real |
| Cierre ordenado | `uvicorn` sin tiempo de gracia: un despliegue corta los flujos SSE abiertos | `--timeout-graceful-shutdown 30` |
| Vectores | Búsqueda exacta (milisegundos con 2.896) | Con un corpus mucho mayor, índice aproximado; `vector` de pgvector indexa hasta 2.000 dimensiones y Gemini da 3.072: reducir con `output_dimensionality` o usar `halfvec` |

## Operación

| Tema | Situación hoy | Camino |
|---|---|---|
| Respaldos | Volumen persistente y `make db-dump` a mano | Respaldos automáticos y restauración probada |
| Observabilidad | Un evento estructurado `consultation` por consulta (sin texto) | Métricas y trazas (spec 009) |
| Contenedores | `make up` pasa al backend la configuración de IA de `.env` (`env_file` opcional) y prepara el índice; **no** calcula vectores (cuestan y piden confirmación) | En el servidor: `drtc-retrieval embed` tras cada ingesta |
| Aprobación de la ingesta | `auto_dev` en local | `manual` en producción (ADR-0011) |
