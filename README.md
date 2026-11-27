# S15 · Análisis de acciones

Herramienta personal para analizar acciones de EUA: técnico, fundamental, valoración, riesgo y sentimiento.
El diseño completo, las decisiones y el roadmap están en [`PLAN.md`](PLAN.md).

## Requisitos

- Docker Engine con Compose (en WSL, ver PLAN.md 6.3)
- Para desarrollo: [uv](https://docs.astral.sh/uv/) (Python 3.13) y pnpm 10 (Node 22)

## Primer arranque

```bash
cp .env.example .env      # y cambia POSTGRES_PASSWORD (también en DATABASE_URL)
make up                   # construye y levanta db, api y worker
```

La app queda en <http://localhost:8000> y la documentación de la API en <http://localhost:8000/api/docs>.
Docker arranca junto con WSL; si WSL estuvo cerrado a la hora de un job, el worker lo corre al arrancar, una sola vez aunque se hayan perdido varios horarios. El historial queda en la tabla `job_runs`.

### Valoración

La pestaña **Valoración** de la ficha calcula un DCF con supuestos precargados (cada uno dice de dónde sale y se puede editar), su sensibilidad al WACC y al crecimiento terminal, el crecimiento implícito en el precio, múltiplos históricos, Graham y DDM, y los resume en un football field. Los supuestos se guardan como escenarios. Con `FRED_API_KEY` la tasa libre de riesgo sale del Treasury a 10 años; sin ella se usa 4 % de referencia.

### Lista de interés y jobs

En **Lista** (`/lista`) agregas los tickers que sigues, con notas y etiquetas; en la ficha, el botón «Agregar a la lista» hace lo mismo. Los tickers de la lista se actualizan solos (horarios de Nueva York):

| Job | Cuándo | Qué hace |
|-----|--------|----------|
| `filings` | Diario, 07:00 | Revisa en la SEC si hay 10-K/10-Q nuevos; solo con filing nuevo descarga `companyfacts` |
| `precios_macro` | Días hábiles de NYSE, 18:30 | Precios de la lista y de SPY, tasa libre de riesgo y snapshot de la lista |
| `mantenimiento` | Domingos, 03:00 | Borra datos vencidos (respuestas crudas, bitácora de llamadas, snapshots de más de un año) |

El **screener** de la misma vista filtra la lista por cualquier métrica, señal, sector, zona de Altman o etiqueta, con presets (Value, Quality, Growth, Dividendos, Magic Formula, Momentum), filtros guardados, columnas a elegir, exportación a CSV y un mapa por sector.

«Actualizar ahora» deja una solicitud que el worker toma en menos de un minuto. El respaldo automático todavía no está en el job de mantenimiento: usa `make backup`.

## Desarrollo

```bash
make api-dev        # API con recarga automática (base s15_dev)
make frontend-dev   # Vite en http://localhost:5173, con /api redirigido a :8000
make worker-dev     # worker desde la terminal
make help           # resto de comandos
```

Bases de datos en el mismo servidor de Postgres: `s15` (uso diario), `s15_dev` (desarrollo) y `s15_test` (pruebas).

### Pruebas y calidad

```bash
cd backend && uv run pytest --cov && uv run ruff check . && uv run mypy   # requiere `make db`
cd frontend && pnpm test && pnpm lint && pnpm typecheck
cd frontend && pnpm gen:api    # regenera los tipos del frontend tras cambiar la API
```

En las pruebas nunca se llama a APIs reales.

### Configuración de proveedores

En `.env`: `SEC_USER_AGENT` ("Nombre correo@dominio") habilita los fundamentales de la SEC y `FRED_API_KEY` la tasa libre de riesgo. Sin ellos la app funciona con precios, técnico y riesgo, y la vista **Estado de datos** (`/datos`) indica qué falta. La prioridad de proveedores está en `backend/config/providers.yaml`.

### Fundamentales

- **Mapa de conceptos:** `backend/src/app/normalization/concepts.yaml` (tags XBRL → conceptos).
- **CIKs anteriores:** `predecessors.yaml`, para empresas que cambiaron de CIK.
- **Reprocesar:** después de cambiar cualquiera de los dos, `make renormalize` (o `make renormalize TICKERS="XOM MCD"`) vuelve a normalizar con las respuestas guardadas, sin llamar a la SEC.
- **Validación:** la tabla contra los 10-K está en [`docs/validacion-muestra.md`](docs/validacion-muestra.md). Los fixtures de regresión se regeneran con `backend/scripts/build_sec_fixtures.py`.

### Glosario

La vista **Glosario** (`/glosario`) explica qué mide cada dato y cómo se calcula; en la ficha, el ícono de ayuda (?) junto a cada métrica lleva a su entrada. El texto está en `backend/src/app/api/glossary.yaml` y las partidas toman sus tags XBRL de `concepts.yaml`. Al agregar un ratio, partida, KPI o indicador, la prueba `tests/api/test_glossary.py` falla hasta que tenga su entrada.

## Estructura

```
backend/    FastAPI + SQLAlchemy + Alembic + worker de jobs (paquete `app`)
frontend/   React + TypeScript + Vite
docker/     scripts de inicialización de la base
```

## Respaldos

```bash
make backup                                   # crea backups/s15-AAAAMMDD-HHMMSS.dump
make restore FILE=backups/s15-....dump        # restaura sobre la base de uso diario
```
