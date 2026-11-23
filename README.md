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
Docker arranca junto con WSL; si WSL estuvo cerrado a la hora de un job, el worker lo recupera al arrancar.

## Desarrollo

```bash
make api-dev        # API con recarga automática (base s15_dev)
make frontend-dev   # Vite en http://localhost:5173, con /api redirigido a :8000
make worker-dev     # worker desde la terminal
make help           # resto de comandos
```

Bases de datos en el mismo servidor de Postgres: `s15` (uso diario), `s15_dev` (desarrollo) y `s15_test` (pruebas).

## Estructura

```
backend/    FastAPI + SQLAlchemy + Alembic + APScheduler (paquete `app`)
frontend/   React + TypeScript + Vite
docker/     scripts de inicialización de la base
```

## Respaldos

```bash
make backup                                   # crea backups/s15-AAAAMMDD-HHMMSS.dump
make restore FILE=backups/s15-....dump        # restaura sobre la base de uso diario
```
