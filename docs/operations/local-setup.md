# Entorno local

## Requisitos

| Herramienta | Versión | Instalación |
|---|---|---|
| uv | ≥ 0.13 | `pip install uv` o el instalador oficial de astral.sh |
| Python | 3.14 | `uv python install 3.14` (uv lo gestiona; no requiere pyenv) |
| nvm + Node | Node 26 (`.nvmrc`) | `nvm install 26` (Angular 22 exige Node ≥ 22.22.3, 24.15 o 26) |
| Docker + Compose | Compose v2+ | — |
| make | — | — |

## Primer arranque

```bash
cp .env.example .env
nvm use                 # Node 26 en este repositorio
make bootstrap
make dev-db && make migrate
make dev-backend        # http://localhost:8000/api/docs
make dev-frontend       # http://localhost:4200
```

## Base de datos de desarrollo: persistente

`make dev-db` levanta PostgreSQL + pgvector con el volumen con nombre `drtc-chatbot_db-data` y `restart: unless-stopped`:
**sobrevive a reiniciar el equipo y Docker, y a `docker compose down`**, y vuelve a arrancar sola. Guarda el corpus ingerido, el índice de
búsqueda y los **vectores de significado** (que cuestan días de cuota del proveedor: ≈ 1.000 textos al día por proyecto en el plan gratuito de Gemini).

```bash
make dev-db && make migrate && make ingest && make index     # primera vez (la ingesta tarda ≈ 1 minuto)
make embed                                                   # vectores: pide confirmación; se detiene solo al llegar al tope diario y se reanuda
make db-dump                                                 # copia a backups/ (ignorada por git); hágala tras cada tanda de vectores
make db-restore FILE=backups/drtc_chatbot-AAAAMMDD-HHMMSS.dump [DEV_DB=otra_base]    # REEMPLAZA el contenido de esa base
```

**Lo único que borra esos datos** es `docker compose down -v`, `docker volume rm drtc-chatbot_db-data` o `docker volume prune` (no los use). `make down` **no**
usa `-v`. Si cambia la ingesta (por ejemplo, una corrección del analizador), cree una base nueva en vez de reingerir encima: renombre la vieja
(`ALTER DATABASE drtc_chatbot RENAME TO drtc_chatbot_<motivo>`), `CREATE DATABASE drtc_chatbot`, `make migrate && make ingest && make index`; las bases viejas
quedan en el mismo volumen.

**Las pruebas nunca usan esta base.** Vacían (`TRUNCATE`) todas las tablas de la base que reciban: por eso `DRTC_TEST_DATABASE_URL` debe apuntar a una base
**desechable cuyo nombre contenga `test`** (`make test-db`) y las pruebas **se niegan** a correr contra otra (`tests/conftest.py`, `assert_disposable_database`).

### Vectores de significado (`embed`)

```bash
cd backend
uv run drtc-retrieval embed --dry-run    # cuánto falta y cuánto costaría; no envía nada
uv run drtc-retrieval embed              # muestra la estimación y el aviso de datos, y pide confirmación
```

Guarda por tandas y se puede repetir: sigue donde quedó. En el plan gratuito de Gemini cada proyecto admite ≈ 1.000 textos
al día (el corpus completo son 2.896); al llegar al tope se detiene solo. Cuente lo guardado con
`docker exec drtc-chatbot-db-1 psql -U drtc -d drtc_chatbot -tAc "select count(*) from retrieval_embeddings"` y haga
`make db-dump` al terminar.

## Probar las consultas (spec 005)

```bash
DRTC_ANSWER_PROVIDER=fake make dev-backend   # demostración, sin IA; none = solo fuentes; gemini|openai = real
make dev-frontend                            # http://localhost:4200/consultas
make consult Q="¿Cuándo se cancela la habilitación de un vehículo?"    # lo mismo por consola
make consult-eval                            # compuerta de respuestas, sin red
```

Con `DRTC_EMBEDDING_PROVIDER=gemini` en `.env`, **también la demostración envía el texto de la pregunta a Google** para
buscar por significado. `make up` (todo en contenedores, web en :8080) usa la configuración de IA de su `.env`.

## Ingesta y pruebas con base de datos

```bash
make test-db          # PostgreSQL+pgvector temporal en :55432 (red de host; no necesita publicar puertos)
export DRTC_TEST_DATABASE_URL=postgresql+psycopg://drtc:drtc@127.0.0.1:55432/drtc_chatbot_test
make test-backend     # corre también las pruebas que necesitan PostgreSQL
make ingest           # (contra la base de desarrollo) carga el manifiesto e ingiere los tres PDF
```

Sin `DRTC_TEST_DATABASE_URL`, las pruebas usan testcontainers (necesitan que Docker publique puertos); si no
hay ninguna base disponible, esas pruebas se omiten en local y **fallan en CI**.

## Puertos

Si otro proyecto ocupa el 8000, use `DRTC_API_HOST_PORT=8010`.

| Servicio | Puerto local | Variable |
|---|---|---|
| PostgreSQL (compose) | 5433 | `DRTC_DB_HOST_PORT` (5432 suele estar ocupado) |
| API | 8000 | `DRTC_API_HOST_PORT` |
| Frontend (contenedor) | 8080 | `DRTC_WEB_HOST_PORT` |
| Frontend (`ng serve`) | 4200 | — |

## Problemas conocidos

**Docker no publica puertos o los contenedores no tienen red** (ocurrió el 17-11-2026 y se resolvió reiniciando Docker) (errores como
`Unable to enable DNAT rule … iptables: No chain/target/match by that name` o `error resolving DNS`
durante `docker build`). Suele pasar en Fedora cuando firewalld se recarga después de que arrancó
Docker y se pierden sus cadenas de iptables. Solución:

```bash
sudo systemctl restart docker   # reinicia también los contenedores en ejecución
```

Mientras tanto, los tests marcados `docker` se omiten si Docker no responde, y se puede construir con
`docker build --network host`.

**`pyenv: version '3.14' is not installed`:** no cree un `.python-version` en `backend/` si usa pyenv;
uv ya selecciona Python 3.14 a partir de `requires-python`.

**Angular pide otra versión de Node:** ejecute `nvm use` en la raíz del repo (lee `.nvmrc`).
