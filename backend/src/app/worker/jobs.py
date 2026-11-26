"""Jobs programados del worker (PLAN.md 2.3).

Por ahora solo hay precios y macro del benchmark. En la fase 2 (entregable 2.1) se suman la
lista de interés y los jobs de filings, analistas, perfiles y mantenimiento.
"""

from datetime import time
from typing import Literal

from sqlalchemy.orm import Session

from app.providers.base import AllProvidersFailed, NotConfigured
from app.providers.registry import Providers
from app.services import company_data as cd
from app.services.macro import RISK_FREE_SHORT, refresh_series
from app.worker.runner import Job, JobContext, JobOutcome
from app.worker.schedule import TradingDays


def daily_symbols(session: Session) -> list[str]:
    """Tickers del job diario. En 2.1 se agrega la lista de interés."""
    return [cd.BENCHMARK]


def _only_not_configured(exc: AllProvidersFailed) -> bool:
    return all(isinstance(err, NotConfigured) for err in exc.errors)


def _outcome(stats: dict[str, int], errors: list[str]) -> JobOutcome:
    if not errors:
        return JobOutcome("success", stats)
    status: Literal["partial", "error"] = (
        "partial" if stats["fresh"] + stats["updated"] > 0 else "error"
    )
    return JobOutcome(status, stats, "; ".join(errors)[:2000])


def prices_and_macro(session: Session, providers: Providers, ctx: JobContext) -> JobOutcome:
    """Precios y tasa libre de riesgo. Lo que ya está al día no se vuelve a pedir."""
    stats = {"fresh": 0, "updated": 0, "failed": 0, "not_configured": 0}
    errors: list[str] = []

    for symbol in daily_symbols(session):
        inst = cd.ensure_instrument(session, providers, symbol, ctx.now)
        if cd.prices_fresh(session, inst, ctx.now):
            stats["fresh"] += 1
            continue
        try:
            problems = cd.ensure_prices(session, providers, inst, ctx.now)
        except cd.NoData as exc:
            problems = [str(exc)]
        if problems:
            stats["failed"] += 1
            errors.append(f"{symbol}: {problems[0]}")
        else:
            stats["updated"] += 1

    # La API también la refresca al abrir Riesgo; si ya se hizo después del horario, basta.
    if cd.risk_free_checked_since(session, ctx.slot):
        stats["fresh"] += 1
    else:
        try:
            refresh_series(session, providers.macro, RISK_FREE_SHORT)
            session.commit()
            stats["updated"] += 1
        except AllProvidersFailed as exc:
            session.commit()  # conserva el intento en data_freshness
            if _only_not_configured(exc):
                stats["not_configured"] += 1
            else:
                stats["failed"] += 1
                errors.append(f"{RISK_FREE_SHORT}: {cd.describe_failure(exc)}")

    return _outcome(stats, errors)


PRICES_AND_MACRO = Job("precios_macro", TradingDays(time(18, 30)), prices_and_macro)
JOBS: tuple[Job, ...] = (PRICES_AND_MACRO,)
