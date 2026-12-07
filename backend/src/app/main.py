"""Aplicación FastAPI. Expone la API bajo `/api` y sirve el frontend compilado."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

from app import __version__
from app.api import (
    alerts,
    backtests,
    companies,
    data_status,
    events,
    glossary,
    health,
    jobs,
    market,
    peers,
    portfolio,
    portfolio_analysis,
    screener,
    search,
    valuation,
    watchlist,
)
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import protect


class SpaStaticFiles(StaticFiles):
    """Sirve el build de Vite y responde `index.html` para las rutas del cliente."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            return await super().get_response("index.html", scope)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)

    app = FastAPI(
        title="S15 — Análisis de acciones",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    for router in (
        health.router,
        search.router,
        companies.router,
        valuation.router,
        peers.router,
        events.router,
        market.router,
        data_status.router,
        glossary.router,
        watchlist.router,
        screener.router,
        portfolio.router,
        portfolio_analysis.router,
        alerts.router,
        backtests.router,
        jobs.router,
    ):
        app.include_router(router, prefix="/api")

    protect(app, settings.allowed_hosts)

    dist: Path | None = settings.frontend_dist
    if dist is not None and (dist / "index.html").is_file():
        app.mount("/", SpaStaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
