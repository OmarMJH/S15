"""Carga de precios y acciones corporativas (PLAN.md 3.3 y 3.4).

- Carga inicial: historial completo en una llamada.
- Actualización: últimos ~10 días hábiles (15 naturales), para cubrir feriados y correcciones.
- Si aparece un split o dividendo nuevo en esa ventana, se recarga el historial completo:
  el proveedor reajusta toda la serie hacia atrás.
- Con el mercado abierto, Yahoo incluye la barra de la sesión en curso con el precio de ese
  momento. No se guarda: `prices_daily` solo tiene cierres (la cotización del día va en
  `intraday_quotes`). Si se guardara, el job de la tarde la tomaría por el cierre.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import CorporateAction, Instrument, PriceDaily
from app.db.upsert import upsert
from app.providers.base import AllProvidersFailed, ChainResult, ProviderChain
from app.providers.registry import PriceProvider
from app.providers.schemas import PriceHistory
from app.services import freshness
from app.services.fundamentals import purge_fundamentals
from app.services.quality import Issue, check_prices

log = logging.getLogger(__name__)

DATASET = "prices"
INCREMENTAL_WINDOW = timedelta(days=15)


@dataclass
class PriceRefresh:
    instrument_id: int
    provider: str
    bars: int
    actions: int
    full_reload: bool
    issues: list[Issue] = field(default_factory=list)


def last_price_date(session: Session, instrument_id: int) -> date | None:
    return session.scalar(
        select(func.max(PriceDaily.date)).where(PriceDaily.instrument_id == instrument_id)
    )


def _known_actions(session: Session, instrument_id: int, since: date) -> set[tuple[date, str]]:
    rows = session.execute(
        select(CorporateAction.date, CorporateAction.type).where(
            CorporateAction.instrument_id == instrument_id, CorporateAction.date >= since
        )
    )
    return {(d, t) for d, t in rows}


def apply_instrument_type(session: Session, instrument: Instrument, history: PriceHistory) -> None:
    """Corrige el tipo con lo que reporta el proveedor de precios.

    Al crear un instrumento solo se conocen como ETF los benchmarks; VOO, IAU o SLV entran como
    acción. Si resulta ser ETF, sus fundamentales (si los había) se borran: la ficha, la lista y
    los jobs dejan de tratarlo como empresa.
    """
    if history.name and not instrument.name:
        instrument.name = history.name
    kind = history.instrument_type
    if kind is None or kind == instrument.type:
        return
    log.info(
        "tipo de instrumento corregido",
        extra={"symbol": instrument.symbol, "from": instrument.type, "to": kind},
    )
    instrument.type = kind
    if kind == "etf":
        purge_fundamentals(session, instrument.id)


def refresh_prices(
    session: Session,
    chain: ProviderChain[PriceProvider],
    instrument: Instrument,
    *,
    force_full: bool = False,
    expected_days: Callable[[date, date], list[date]] | None = None,
    until: date | None = None,
) -> PriceRefresh:
    """Descarga, valida y guarda precios. Si todos los proveedores fallan, registra el error
    en `data_freshness` y relanza `AllProvidersFailed` (los datos previos quedan intactos).

    `until` es la última sesión cerrada: las barras posteriores (la sesión en curso) se
    descartan."""
    last = last_price_date(session, instrument.id)
    start = None if force_full or last is None else last - INCREMENTAL_WINDOW

    def fetch(since: date | None) -> ChainResult[PriceHistory]:
        return chain.run(
            lambda p: p.get_history(instrument.symbol, since, instrument_id=instrument.id)
        )

    try:
        result = fetch(start)
        full_reload = start is None
        if start is not None:
            known = _known_actions(session, instrument.id, start)
            new = [a for a in result.value.actions if (a.date, a.type) not in known]
            if new:
                log.info(
                    "acción corporativa nueva; se recarga el historial completo",
                    extra={
                        "symbol": instrument.symbol,
                        "actions": [a.model_dump(mode="json") for a in new],
                    },
                )
                result = fetch(None)
                full_reload = True
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, instrument.id, DATASET, str(exc))
        raise

    history = result.value
    if until is not None:
        history = history.model_copy(update={"bars": [b for b in history.bars if b.date <= until]})
    apply_instrument_type(session, instrument, history)
    upsert(
        session,
        PriceDaily,
        [
            {
                "instrument_id": instrument.id,
                "date": b.date,
                "open": b.open,
                "high": b.high,
                "low": b.low,
                "close": b.close,
                "adj_close": b.adj_close,
                "volume": b.volume,
                "source": result.provider,
            }
            for b in history.bars
        ],
    )
    upsert(
        session,
        CorporateAction,
        [
            {
                "instrument_id": instrument.id,
                "date": a.date,
                "type": a.type,
                "value": a.value,
                "source": result.provider,
            }
            for a in history.actions
        ],
    )
    issues = check_prices(
        history.bars,
        [a.date for a in history.actions if a.type == "split"],
        expected_days=expected_days,
    )
    freshness.record_issues(session, instrument.id, DATASET, issues)
    freshness.mark_success(session, instrument.id, DATASET, result.provider)
    return PriceRefresh(
        instrument_id=instrument.id,
        provider=result.provider,
        bars=len(history.bars),
        actions=len(history.actions),
        full_reload=full_reload,
        issues=issues,
    )
