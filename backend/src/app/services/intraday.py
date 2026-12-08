"""Recorrido intradía de la lista: vistas Día y Semana (PLAN.md 4.5.2, M2).

Lee las barras de 15 minutos que guarda el job `cotizaciones` (`intraday_bars`) y las alinea
en una misma rejilla de horarios para todos los tickers: la de la última sesión con barras
(Día) o la de las últimas 5 (Semana). Los horarios que todavía no llegan quedan en `None`, así
que con el mercado abierto se ve cuánto falta de la sesión.

Cada barra se dibuja en su hora de inicio con su cierre (como Yahoo): la barra en curso queda
en la hora de la última actualización. El cambio se mide contra el último cierre guardado
antes del rango (sin ajustar, como el cambio del día de la lista).
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.core.market_calendar import NEW_YORK, MarketSession, sessions
from app.db.models import Instrument, IntradayBar, PriceDaily
from app.services.quotes import current_snapshots

BAR_MINUTES = 15  # el intervalo que pide el proveedor (`INTRADAY_INTERVAL`)
BAR = timedelta(minutes=BAR_MINUTES)
RANGE_SESSIONS = {"1D": 1, "1S": 5}


@dataclass(frozen=True)
class Series:
    instrument: Instrument
    reference: float | None  # último cierre antes del rango
    prices: list[float | None]  # cierre de cada barra, alineado con `IntradayView.slots`
    last: float | None  # precio vigente (el de la lista) o, si no es del rango, la última barra
    change: float | None


@dataclass(frozen=True)
class IntradayView:
    sessions: list[MarketSession]
    slots: list[datetime]
    series: list[Series]
    base_day: date | None  # fecha del cierre contra el que se mide el cambio
    updated_at: datetime | None  # última descarga de barras del rango
    live: bool  # la última sesión del rango sigue abierta


def slots_for(window: Sequence[MarketSession]) -> list[datetime]:
    """Inicio de cada barra de 15 minutos de las sesiones (respeta cierres anticipados)."""
    slots: list[datetime] = []
    for market in window:
        moment = market.open
        while moment < market.close:
            slots.append(moment)
            moment += BAR
    return slots


def _closes_before(
    session: Session, ids: Sequence[int], day: date
) -> dict[int, tuple[date, float]]:
    rows = session.execute(
        select(PriceDaily.instrument_id, PriceDaily.date, PriceDaily.close)
        .where(PriceDaily.instrument_id.in_(ids), PriceDaily.date < day)
        .ext(distinct_on(PriceDaily.instrument_id))
        .order_by(PriceDaily.instrument_id, PriceDaily.date.desc())
    )
    return {r.instrument_id: (r.date, r.close) for r in rows}


def _current_price(snap: dict[str, Any] | None, day: date) -> float | None:
    if not snap or snap.get("as_of") != day.isoformat():
        return None
    price = snap.get("values", {}).get("price")
    return float(price) if price is not None else None


def intraday_view(
    session: Session, instruments: Sequence[Instrument], now: datetime, range_: str
) -> IntradayView:
    """Rejilla de la última sesión con barras (`1D`) o de las últimas 5 (`1S`)."""
    ids = [i.id for i in instruments]
    latest = (
        session.scalar(select(func.max(IntradayBar.ts)).where(IntradayBar.instrument_id.in_(ids)))
        if ids
        else None
    )
    if latest is None:
        empty = [Series(i, None, [], None, None) for i in instruments]
        return IntradayView([], [], empty, None, None, live=False)

    last_day = latest.astimezone(NEW_YORK).date()
    window = sessions(last_day - timedelta(days=14), last_day)[-RANGE_SESSIONS[range_] :]
    slots = slots_for(window)
    rows = session.execute(
        select(IntradayBar.instrument_id, IntradayBar.ts, IntradayBar.close, IntradayBar.loaded_at)
        .where(
            IntradayBar.instrument_id.in_(ids),
            IntradayBar.ts >= window[0].open,
            IntradayBar.ts < window[-1].close,
        )
        .order_by(IntradayBar.ts)
    )
    closes: dict[int, dict[datetime, float]] = defaultdict(dict)
    updated_at: datetime | None = None
    for row in rows:
        closes[row.instrument_id][row.ts] = row.close
        updated_at = row.loaded_at if updated_at is None else max(updated_at, row.loaded_at)

    references = _closes_before(session, ids, window[0].day)
    snaps = current_snapshots(session, instruments)
    series: list[Series] = []
    for inst in instruments:
        prices = [closes[inst.id].get(slot) for slot in slots]
        last = _current_price(snaps.get(inst.id), window[-1].day)
        if last is None:
            last = next((p for p in reversed(prices) if p is not None), None)
        reference = references.get(inst.id, (None, None))[1]
        change = last / reference - 1 if last is not None and reference else None
        series.append(Series(inst, reference, prices, last, change))

    base_days = [d for d, _ in references.values()]
    return IntradayView(
        sessions=list(window),
        slots=slots,
        series=series,
        base_day=max(base_days) if base_days else None,
        updated_at=updated_at,
        live=window[-1].open <= now < window[-1].close,
    )


def load_bars(
    session: Session, instrument_id: int, range_: str
) -> tuple[pd.DataFrame, pd.Timestamp | None]:
    """Barras de 15 minutos guardadas (índice en hora de Nueva York) e inicio del rango.

    Devuelve todas las guardadas para que los indicadores tengan con qué calentar; el rango
    visible empieza en la apertura de la última sesión (`1D`) o de la quinta más reciente (`1S`).
    """
    rows = session.execute(
        select(
            IntradayBar.ts,
            IntradayBar.open,
            IntradayBar.high,
            IntradayBar.low,
            IntradayBar.close,
            IntradayBar.volume,
        )
        .where(IntradayBar.instrument_id == instrument_id)
        .order_by(IntradayBar.ts)
    ).all()
    columns = ["open", "high", "low", "close", "volume"]
    if not rows:
        empty = pd.DatetimeIndex([], tz=NEW_YORK, name="ts")
        return pd.DataFrame(columns=columns, index=empty, dtype=float), None
    frame = pd.DataFrame(rows, columns=["ts", *columns])
    frame.index = pd.DatetimeIndex(pd.to_datetime(frame.pop("ts"), utc=True)).tz_convert(NEW_YORK)
    frame = frame.astype(float)
    last_day = frame.index[-1].date()
    window = sessions(last_day - timedelta(days=14), last_day)[-RANGE_SESSIONS[range_] :]
    return frame, pd.Timestamp(window[0].open) if window else None
