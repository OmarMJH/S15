"""Cotizaciones intradía de la lista de interés.

Con el mercado abierto, el job `cotizaciones` pide el precio de cada ticker de la lista cada N
minutos (preferencia `quote_interval_minutes`, 1 h por omisión) y recalcula su foto con esa
cotización como barra provisional del día. Es una capa encima del cierre: no escribe en
`prices_daily` ni en `metrics_snapshot`, así que la ficha, el backtesting y las alertas siguen
con cierres. En cuanto el job de precios guarda el cierre de la sesión, la cotización deja de
usarse (la foto de cierre es igual o más nueva).
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.market_calendar import NEW_YORK, current_session, trading_days
from app.db.models import Instrument, IntradayQuote
from app.db.upsert import upsert
from app.providers.base import AllProvidersFailed
from app.providers.registry import Providers
from app.providers.schemas import QuoteIn
from app.services import company_data as cd
from app.services import freshness
from app.services.prices import last_price_date
from app.services.snapshot import (
    SNAPSHOT_VERSION,
    LiveQuote,
    SnapshotContext,
    compute_snapshot,
    latest_snapshots,
    refresh_snapshots,
)

log = logging.getLogger(__name__)

DATASET = "quotes"


@dataclass(frozen=True)
class QuoteOutcome:
    status: Literal["updated", "fresh", "failed"]
    warning: str | None = None


def _previous_session(day: date) -> date | None:
    earlier = trading_days(day - timedelta(days=10), day - timedelta(days=1))
    return earlier[-1] if earlier else None


def _live(row: IntradayQuote | QuoteIn, day: date) -> LiveQuote:
    return LiveQuote(
        day=day,
        quote_at=row.quote_at,
        price=row.price,
        open=row.open,
        high=row.high,
        low=row.low,
        volume=row.volume,
    )


def refresh_quote(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    ctx: SnapshotContext,
) -> QuoteOutcome:
    """Pide la cotización del ticker y guarda su foto con ella.

    - Si el cierre de la sesión ya está guardado, no hace nada (por ejemplo, al recuperar el
      horario de las 16:05 después del job de precios).
    - Si la sesión ya cerró y se publicó (30 min después del cierre) pero falta su cierre,
      descarga el cierre en lugar de una cotización y recalcula la foto de cierre: es lo que
      haría el job de precios, adelantado.
    """
    day = current_session(now).day
    last = last_price_date(session, inst.id)
    if last is not None and last >= day:
        return QuoteOutcome("fresh")
    # La barra provisional va justo después del cierre anterior: si falta, se completa.
    try:
        warnings = cd.ensure_prices(session, providers, inst, now)
    except cd.NoData as exc:
        return QuoteOutcome("failed", str(exc))
    last = last_price_date(session, inst.id)
    if last is not None and last >= day:
        refresh_snapshots(session, [inst], ctx)
        session.commit()
        return QuoteOutcome("updated")
    try:
        result = providers.prices.run(lambda p: p.get_quote(inst.symbol))
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, inst.id, DATASET, str(exc))
        session.commit()
        return QuoteOutcome("failed", f"cotización: {cd.describe_failure(exc)}")
    quote = result.value
    quote_day = quote.quote_at.astimezone(NEW_YORK).date()
    last = last_price_date(session, inst.id)
    freshness.mark_success(session, inst.id, DATASET, result.provider)
    if last is not None and quote_day <= last:
        # Antes de la primera operación del día el proveedor repite el último cierre.
        session.commit()
        return QuoteOutcome("fresh")
    if last is not None and last != _previous_session(quote_day):
        session.commit()
        reason = warnings[0] if warnings else f"falta el cierre anterior a {quote_day}"
        return QuoteOutcome("failed", f"sin barra provisional: {reason}")
    snapshot = compute_snapshot(session, inst, ctx, _live(quote, quote_day))
    upsert(
        session,
        IntradayQuote,
        [
            {
                "instrument_id": inst.id,
                "session_date": quote_day,
                "quote_at": quote.quote_at,
                "price": quote.price,
                "open": quote.open,
                "high": quote.high,
                "low": quote.low,
                "volume": quote.volume,
                "source": result.provider,
                "snapshot": snapshot,
            }
        ],
    )
    session.commit()
    return QuoteOutcome("updated")


def current_snapshots(
    session: Session, instruments: Iterable[Instrument]
) -> dict[int, dict[str, Any]]:
    """Foto vigente de cada instrumento: la de la cotización si es de una sesión posterior al
    último cierre guardado; si no, la de cierre (`latest_snapshots`)."""
    ids = [i.id for i in instruments]
    snaps = latest_snapshots(session, ids)
    if not ids:
        return snaps
    for quote in session.scalars(select(IntradayQuote).where(IntradayQuote.instrument_id.in_(ids))):
        live = quote.snapshot
        base = snaps.get(quote.instrument_id)
        if not live or live.get("version") != SNAPSHOT_VERSION:
            continue
        if base is not None and date.fromisoformat(base["as_of"]) >= quote.session_date:
            continue
        snaps[quote.instrument_id] = dict(live)
    return snaps
