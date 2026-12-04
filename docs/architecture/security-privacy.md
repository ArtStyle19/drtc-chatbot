# Seguridad y privacidad

## Estado actual (MVP sin login, ADR-0007)

- Todos los usuarios son anónimos; el navegador envía un identificador aleatorio (`X-Session-Id`)
  que no contiene datos personales y que el backend valida como UUID.
- Solo se expone a la red interna o detrás del proxy de la DRTC mientras dure la etapa de pruebas.
- CORS limitado a los orígenes configurados (`DRTC_CORS_ALLOWED_ORIGINS`).

## Controles

| Riesgo | Control |
|---|---|
| Filtración de claves | Claves solo en el backend (variables `DRTC_*`), `.env` ignorado por git, hook gitleaks, nunca en el frontend |
| Datos personales enviados a terceros | Al proveedor van la **pregunta** y los pasajes necesarios. DNI, RUC, teléfonos, correos y placas se ocultan antes de buscar y de redactar (spec 005); **los nombres no se pueden ocultar** y la pantalla lo advierte; «Buscar en el texto» no recibe una pregunta que traía datos ocultados; Ley N.° 29733 |
| Lo que se pregunta (spec 005) | La pregunta viaja en el cuerpo, nunca en la dirección; **no se guarda ni se registra** la pregunta ni la respuesta (solo métricas, con una lista cerrada de campos); errores y 422 no la repiten; las trazas no imprimen variables locales; probado con una cadena canario en cada ruta |
| Lo que la gente busca (spec 004) | El texto de una búsqueda **no se guarda ni se registra** (solo su tamaño, el modo y la latencia); las respuestas 422 no lo devuelven; la aplicación, `uvicorn` y `nginx` no escriben la cadena de consulta ni el `Referer`; la interfaz avisa que puede enviarse a un servicio externo y pide no escribir datos personales; escribir en el encabezado nunca llega al proveedor. Verificado con el stack real (0 apariciones de un texto sensible inventado en los registros) |
| La conversación y los votos (spec 006) | La conversación vive **solo en el navegador** (`sessionStorage`: se borra al cerrar la pestaña) y guarda lo que el servidor devolvió, ya ocultado. Con un seguimiento viajan hasta 3 turnos previos (preguntas y conclusiones); el servidor los vuelve a ocultar, los trata como datos y **no los guarda**; la redacción no los recibe. Los votos guardan voto, motivo de una lista cerrada y datos técnicos de un **comprobante firmado** (HMAC); la tabla `consultation_feedback` no tiene columnas de texto y sus `CHECK` rechazan cualquier valor fuera de las listas. Probado con canario y con la base real |
| Configuración que no arranca | Los errores de configuración no repiten lo recibido (`hide_input_in_errors`): una clave o el secreto de los votos no aparecen en el mensaje |
| Plan gratuito de Google (Gemini) | Según sus términos (2026-03), en un proyecto **sin facturación** Google usa lo enviado para mejorar sus productos y **revisores humanos pueden leerlo**; en uno **de pago** no lo usa para mejorar productos. Mientras `DRTC_EMBEDDING_PROVIDER=gemini` esté activo, lo que se escribe en `/buscar` también viaja a Google: solo texto de normas y preguntas de prueba. Para usuarios reales: proyecto de pago o modelo local, y revisión con Asesoría Jurídica (Ley N.° 29733, transferencia de datos al extranjero). El CLI muestra este aviso antes de enviar |
| Clave de API en errores o registros | `SecretStr`; los errores del proveedor son mensajes fijos (sin clave ni texto enviado); el proveedor falso se rechaza en staging/producción |
| Gasto no intencionado | Todo comando que envía texto a un proveedor (`embed`, `eval` con significado o con modelo real, `drtc-consult ask`, `eval-followups` con `real` o `hybrid`) imprime la estimación y el aviso y pide confirmación; sin `--yes` en una terminal no interactiva **no envía nada**. En la aplicación: topes por pregunta, por minuto, de simultáneas y diario (en memoria) |
| Prompt injection desde documentos | Documentos tratados como datos, delimitados; salida validada contra esquema; citas validadas |
| Prompt injection desde la conversación (spec 006) | La conversación va delimitada y escapada al analizador; la reformulación debe ser una pregunta y no puede agregar referencias ni cifras (si no, se buscan las dos preguntas juntas); 8 ataques en la compuerta |
| Respuestas engañosas | Validación de citas, abstención, sello de vigencia, aviso "orientativo" |
| Errores que filtran detalles | RFC 9457 con mensaje genérico en 500; detalle solo en logs con `request_id` |
| Contenedores | Imágenes no-root, healthchecks, puertos ligados a 127.0.0.1 en desarrollo |
| Dependencias | Versiones fijadas en `uv.lock` y `package-lock.json`; actualización periódica |
| Auditoría | `request_id` en cada respuesta y log; un evento `consultation` por consulta (resultado, proveedor y modelo, huellas del prompt y de la evidencia, tokens, costo, latencias), **sin texto** |

## Proveedores de IA (spec 005)

El proveedor se elige de forma explícita (`DRTC_ANSWER_PROVIDER`: `none` por defecto). Antes de enviar se muestra su aviso
de datos: **Gemini sin facturación**, Google puede usar y revisar lo enviado (solo normas y preguntas de prueba);
**OpenAI**, registros de abuso hasta 30 días (se envía `store=false`). En producción un proveedor externo exige
`DRTC_AI_DATA_POLICY_ACCEPTED=true`. Pendiente con la DRTC: qué datos de casos reales pueden enviarse.
Ver [production-notes](../operations/production-notes.md).

Con un seguimiento, el **modelo rápido** del mismo proveedor (`DRTC_GEMINI_FAST_MODEL` / `DRTC_OPENAI_FAST_MODEL`) recibe
también las preguntas anteriores y sus conclusiones, ya ocultadas; la pantalla lo avisa.

## Futuro (specs 007 y 010)

- Login con la sesión del sistema DRTC o OIDC; roles (OAJ, SDT, DCT…) → permisos.
- Modo público: límites de solicitudes, protección contra abuso y bots, TLS, monitoreo.
