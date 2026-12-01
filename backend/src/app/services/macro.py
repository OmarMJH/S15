"""Carga de series macro (PLAN.md 3.6): inicial completa, luego incremental.

La carga incremental vuelve a pedir los últimos 90 días: FRED revisa el PIB, el CPI o el
desempleo de meses anteriores, y el upsert reemplaza los valores revisados.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import MacroObservation, MacroSeries
from app.db.upsert import upsert
from app.providers.base import AllProvidersFailed, ProviderChain
from app.providers.registry import MacroProvider
from app.services import freshness

# Tasas libres de riesgo de PLAN.md 1.2.
RISK_FREE_SHORT = "DTB3"  # Sharpe y Sortino
RISK_FREE_LONG = "DGS10"  # CAPM y DCF
REVISION_WINDOW = timedelta(days=90)


@dataclass
class MacroRefresh:
    series_id: str
    provider: str
    observations: int


def last_observation_date(session: Session, series_id: str) -> date | None:
    return session.scalar(
        select(func.max(MacroObservation.date)).where(MacroObservation.series_id == series_id)
    )


def refresh_series(
    session: Session, chain: ProviderChain[MacroProvider], series_id: str
) -> MacroRefresh:
    dataset = f"macro:{series_id}"
    last = last_observation_date(session, series_id)
    start = last - REVISION_WINDOW if last else None
    try:
        result = chain.run(lambda p: p.get_series(series_id, start))
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, None, dataset, str(exc))
        raise
    data = result.value
    upsert(
        session,
        MacroSeries,
        [
            {
                "series_id": series_id,
                "name": data.title or series_id,
                "units": data.units,
                "frequency": data.frequency,
                "source": result.provider,
            }
        ],
    )
    upsert(
        session,
        MacroObservation,
        [{"series_id": series_id, "date": o.date, "value": o.value} for o in data.observations],
    )
    freshness.mark_success(session, None, dataset, result.provider)
    return MacroRefresh(series_id, result.provider, len(data.observations))
