"""Cotizaciones intradía de la lista de interés.

Con el mercado abierto, el job `cotizaciones` pide el precio de cada ticker de la lista cada N
minutos (preferencia `quote_interval_minutes`, 1 h por omisión) y recalcula su foto con esa
cotización como barra provisional del día. Es una capa encima del cierre: no escribe en
`prices_daily` ni en `metrics_snapshot`, así que la ficha, el backtesting y las alertas siguen
con cierres. En cuanto el job de precios guarda el cierre de la sesión, la cotización deja de
usarse (la foto de cierre es igual o más nueva).

La misma consulta trae las barras de 15 minutos de las últimas 5 sesiones (`intraday_bars`),
que dibujan las vistas Día y Semana de la lista. Después del cierre se piden una vez más si
la última descarga fue antes de que terminara la sesión, para que el día quede completo.
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.market_calendar import NEW_YORK, MarketSession, current_session, trading_days
from app.db.models import Instrument, IntradayBar, IntradayQuote
from app.db.upsert import upsert
from app.providers.base import AllProvidersFailed, ChainResult
from app.providers.registry import Providers
from app.providers.schemas import IntradayIn, QuoteIn
from app.services import app_settings, freshness
from app.services import company_data as cd
from app.services.prices import last_price_date
from app.services.snapshot import (
    SNAPSHOT_VERSION,
    LiveQuote,
    SnapshotContext,
    compute_snapshot,
    latest_snapshots,
    refresh_snapshots,
)
from app.worker.schedule import DuringSession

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


def _bars_complete(session: Session, inst: Instrument, market: MarketSession) -> bool:
    """¿Las barras de la sesión se descargaron después de que cerró?"""
    loaded = session.scalar(
        select(func.max(IntradayBar.loaded_at)).where(
            IntradayBar.instrument_id == inst.id, IntradayBar.ts >= market.open
        )
    )
    return loaded is not None and loaded >= market.close


def _fetch(
    session: Session, providers: Providers, inst: Instrument, now: datetime
) -> ChainResult[IntradayIn] | QuoteOutcome:
    """Pide la cotización con las barras y guarda las barras; si falla, el resultado fallido."""
    try:
        result = providers.prices.run(lambda p: p.get_intraday(inst.symbol))
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, inst.id, DATASET, str(exc))
        session.commit()
        return QuoteOutcome("failed", f"cotización: {cd.describe_failure(exc)}")
    freshness.mark_success(session, inst.id, DATASET, result.provider)
    upsert(
        session,
        IntradayBar,
        [
            {
                "instrument_id": inst.id,
                "ts": bar.ts,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
                "source": result.provider,
                "loaded_at": now,  # el reloj del job: decide si la sesión quedó completa
            }
            for bar in result.value.bars
        ],
    )
    return result


def _complete_bars(
    session: Session, providers: Providers, inst: Instrument, market: MarketSession, now: datetime
) -> QuoteOutcome:
    """Con la sesión cerrada, trae sus barras una vez más si quedaron a medias."""
    if _bars_complete(session, inst, market):
        return QuoteOutcome("fresh")
    fetched = _fetch(session, providers, inst, now)
    if isinstance(fetched, QuoteOutcome):
        return fetched
    session.commit()
    return QuoteOutcome("updated")


def ensure_intraday(
    session: Session, providers: Providers, inst: Instrument, now: datetime
) -> list[str]:
    """Barras de 15 minutos al día para la ficha (rangos 1D y 1S), de cualquier ticker.

    Van al ritmo de las cotizaciones de la lista: se piden si la última descarga es anterior al
    último horario del intervalo elegido (cada hora por omisión, también con «solo al cierre»),
    o si nunca se descargaron. Así un ticker de la lista casi nunca cuesta una llamada más.
    """
    minutes = app_settings.quote_interval(session) or app_settings.DEFAULT_QUOTE_INTERVAL
    due = DuringSession(minutes).last_slot(now)
    loaded = session.scalar(
        select(func.max(IntradayBar.loaded_at)).where(IntradayBar.instrument_id == inst.id)
    )
    if loaded is not None and (due is None or loaded >= due):
        return []
    fetched = _fetch(session, providers, inst, now)
    if isinstance(fetched, QuoteOutcome):
        return [f"Barras de 15 min: {fetched.warning}"]
    session.commit()
    return []


def refresh_quote(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    ctx: SnapshotContext,
) -> QuoteOutcome:
    """Pide la cotización del ticker y guarda su foto con ella (y sus barras de 15 minutos).

    - Si el cierre de la sesión ya está guardado, solo completa sus barras si hace falta (por
      ejemplo, al recuperar el horario de las 16:05 después del job de precios).
    - Si la sesión ya cerró y se publicó (30 min después del cierre) pero falta su cierre,
      descarga el cierre en lugar de una cotización y recalcula la foto de cierre: es lo que
      haría el job de precios, adelantado.
    """
    market = current_session(now)
    day = market.day
    last = last_price_date(session, inst.id)
    if last is not None and last >= day:
        return _complete_bars(session, providers, inst, market, now)
    # La barra provisional va justo después del cierre anterior: si falta, se completa.
    try:
        warnings = cd.ensure_prices(session, providers, inst, now)
    except cd.NoData as exc:
        return QuoteOutcome("failed", str(exc))
    last = last_price_date(session, inst.id)
    if last is not None and last >= day:
        refresh_snapshots(session, [inst], ctx)
        session.commit()
        return QuoteOutcome(
            "updated", _complete_bars(session, providers, inst, market, now).warning
        )
    fetched = _fetch(session, providers, inst, now)
    if isinstance(fetched, QuoteOutcome):
        return fetched
    quote = fetched.value.quote
    quote_day = quote.quote_at.astimezone(NEW_YORK).date()
    last = last_price_date(session, inst.id)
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
                "source": fetched.provider,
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
