.DEFAULT_GOAL := help
.PHONY: help up down logs ps renormalize db api-dev worker-dev frontend-dev backup restore

help: ## Lista los comandos disponibles
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

# --- Uso diario (Docker Compose) ---
up: ## Construye y levanta db, api y worker
	docker compose up -d --build

down: ## Detiene los servicios (los datos se conservan)
	docker compose down

logs: ## Sigue los logs de api y worker
	docker compose logs -f api worker

ps: ## Estado de los servicios
	docker compose ps

renormalize: ## Reprocesa fundamentales sin descargar: make renormalize [TICKERS="AAPL MSFT"]
	docker compose exec api python -m app.cli renormalize $(TICKERS)

# --- Desarrollo ---
db: ## Levanta solo la base de datos
	docker compose up -d db

api-dev: db ## API con recarga automática contra la base s15_dev
	cd backend && uv run alembic upgrade head && uv run uvicorn app.main:app --reload --port 8000

worker-dev: db ## Worker desde la terminal contra la base s15_dev
	cd backend && uv run python -m app.worker

frontend-dev: ## Servidor de Vite (redirige /api a :8000)
	cd frontend && pnpm dev

# --- Respaldos (PLAN.md 6.5) ---
backup: ## Respaldo de la base de uso diario en backups/
	@mkdir -p backups
	docker compose exec -T db sh -c 'pg_dump -U "$$POSTGRES_USER" -Fc "$$POSTGRES_DB"' > backups/s15-$$(date +%Y%m%d-%H%M%S).dump
	@ls -1t backups | head -1

restore: ## Restaura un respaldo: make restore FILE=backups/s15-AAAAMMDD-HHMMSS.dump
	@test -n "$(FILE)" || (echo "Uso: make restore FILE=backups/<archivo>.dump" && exit 1)
	docker compose exec -T db sh -c 'pg_restore -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" --clean --if-exists' < $(FILE)
