"""Dashboard de mercado (módulo L y resumen de la lista, PLAN.md 1.14 y 1.18).

`GET /market` solo lee lo guardado; lo que falte (la primera vez, antes del primer job) sale en
`pending_symbols` y `pending_series` para que el frontend lo pida uno por uno.
"""

from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.events import _event
from app.api.schemas import (
    CurvePointOut,
    MacroOut,
    MacroPointOut,
    MarketOut,
    MoverOut,
    QuoteOut,
    SectorOut,
    WatchEventOut,
    YieldCurveOut,
)
from app.db.models import CalendarEvent, Instrument, WatchlistItem
from app.normalization.sectors import SECTOR_ETFS
from app.providers.base import AllProvidersFailed
from app.services import company_data as cd
from app.services import market as mk
from app.services.macro import refresh_series
from app.services.quotes import current_snapshots
from app.services.readers import load_macro
from app.services.watchlist import watchlist_instruments

router = APIRouter(prefix="/market", tags=["mercado"])

MOVERS = 5
EVENTS_AHEAD = timedelta(days=60)


def _quote_out(q: mk.Quote) -> QuoteOut:
    return QuoteOut(
        symbol=q.symbol, name=q.name, price=q.price, as_of=q.as_of, returns=q.returns, spark=q.spark
    )


def _point(p: mk.MacroPoint | None) -> MacroPointOut | None:
    return MacroPointOut(date=p.date, value=p.value) if p else None


@router.get("", response_model=MarketOut, summary="Dashboard de mercado (módulo L)")
def market(
    session: SessionDep,
    now: NowDep,
    range_: Annotated[Literal["1A", "5A", "20A"], Query(alias="range")] = "5A",
) -> MarketOut:
    pending_symbols: list[str] = []
    indices = []
    for symbol, name in mk.INDICES:
        q = mk.quote(session, symbol, name)
        if q is None:
            pending_symbols.append(symbol)
        else:
            indices.append(_quote_out(q))
    sectors = []
    for sector, etf in SECTOR_ETFS.items():
        q = mk.quote(session, etf, sector)
        if q is None:
            pending_symbols.append(etf)
        else:
            sectors.append(SectorOut(sector=sector, **_quote_out(q).model_dump()))

    pending_series = [s for s in mk.ALL_SERIES if load_macro(session, s).empty]
    views = [mk.macro_view(session, spec, range_) for spec in mk.MACRO]
    curve = mk.yield_curve(session)

    # Lista de interés: las que más subieron y bajaron en el día, y sus próximos eventos.
    watch = watchlist_instruments(session)
    snaps = current_snapshots(session, watch)  # con la cotización del momento, si la hay
    movers = [
        MoverOut(
            ticker=i.symbol,
            name=i.name,
            price=snaps[i.id]["values"].get("price"),
            change_1d=snaps[i.id]["values"].get("change_1d"),
        )
        for i in watch
        if i.id in snaps and snaps[i.id].get("values", {}).get("change_1d") is not None
    ]
    movers.sort(key=lambda m: m.change_1d or 0.0, reverse=True)
    gainers = [m for m in movers if (m.change_1d or 0) > 0][:MOVERS]
    losers = [m for m in reversed(movers) if (m.change_1d or 0) < 0][:MOVERS]
    today = now.date()
    rows = session.execute(
        select(Instrument.symbol, CalendarEvent)
        .join(CalendarEvent, CalendarEvent.instrument_id == Instrument.id)
        .join(WatchlistItem, WatchlistItem.instrument_id == Instrument.id)
        .where(CalendarEvent.date >= today, CalendarEvent.date <= today + EVENTS_AHEAD)
        .order_by(CalendarEvent.date, Instrument.symbol)
    ).all()
    events = []
    for symbol, event in rows:
        out = _event(event)
        events.append(
            WatchEventOut(
                ticker=symbol,
                date=out.date,
                type=out.type,
                label=out.label,
                detail=out.detail,
            )
        )

    spy = next((q for q in indices if q.symbol == "SPY"), None)
    return MarketOut(
        as_of=spy.as_of if spy else None,
        indices=indices,
        sectors=sectors,
        macro=[
            MacroOut(
                series_id=v.spec.series_id,
                label=v.spec.label,
                group=v.spec.group,
                unit=v.spec.unit,
                note=v.spec.note,
                last=_point(v.last),
                previous=_point(v.previous),
                year_ago=_point(v.year_ago),
                history=[MacroPointOut(date=p.date, value=p.value) for p in v.history],
            )
            for v in views
        ],
        macro_range=range_,
        yield_curve=YieldCurveOut(
            as_of=curve.as_of,
            year_ago_date=curve.year_ago_date,
            today=[CurvePointOut(label=p.label, years=p.years, value=p.value) for p in curve.today],
            year_ago=[
                CurvePointOut(label=p.label, years=p.years, value=p.value) for p in curve.year_ago
            ],
        ),
        gainers=gainers,
        losers=losers,
        events=events,
        pending_symbols=pending_symbols,
        pending_series=pending_series,
        warnings=[],
    )


@router.post("/series/{series_id}", response_model=MacroPointOut | None, summary="Carga una serie")
def load_series(
    series_id: str, session: SessionDep, providers: ProvidersDep
) -> MacroPointOut | None:
    """Descarga una serie del dashboard (solo las de la lista: no es un proxy de FRED)."""
    if series_id not in mk.ALL_SERIES:
        raise HTTPException(status_code=404, detail=f"{series_id} no es una serie del dashboard")
    try:
        refresh_series(session, providers.macro, series_id)
        session.commit()
    except AllProvidersFailed as exc:
        session.commit()
        raise HTTPException(status_code=503, detail=cd.describe_failure(exc)) from exc
    series = load_macro(session, series_id)
    if series.empty:
        return None
    return MacroPointOut(date=series.index[-1].date(), value=float(series.iloc[-1]))
