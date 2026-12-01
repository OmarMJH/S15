"""Pares y comparador (módulo H, PLAN.md 1.10).

- `GET /companies/{t}/peers`: la empresa, sus pares con datos en caché y lo que falta cargar.
  No descarga datos de los pares (eso tardaría decenas de segundos): el frontend llama a
  `POST /compare/load/{t}` por cada pendiente y vuelve a pedir la tabla.
- `PUT`/`DELETE /companies/{t}/peers`: lista manual o volver a la del proveedor.
- `GET /compare`: 2–5 tickers lado a lado (comparador libre).
- `GET /compare/performance`: rendimiento total en base 100 con precios guardados.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.api.companies import _ensure_prices, _resolve
from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.labels import LIST_FIELD_GROUPS
from app.api.schemas import (
    CompareGroupOut,
    CompareMetricOut,
    CompareOut,
    CompareRowOut,
    LoadOut,
    PeersIn,
    PeersOut,
    PerformanceOut,
    PerformanceSeriesOut,
)
from app.db.models import CompanyProfile
from app.normalization.sectors import SECTOR_ETFS, industry_label, sector_for
from app.providers.base import AllProvidersFailed
from app.services import company_data as cd
from app.services import compare as cmp
from app.services import peers as pr

router = APIRouter(tags=["pares"])

TickerPath = Annotated[str, "Ticker de la acción"]
_LABELS = {key: (label, fmt) for _, _, items in LIST_FIELD_GROUPS for key, label, fmt in items}


def _metrics() -> list[CompareMetricOut]:
    return [
        CompareMetricOut(
            key=m.key,
            label=_LABELS[m.key][0],
            format=_LABELS[m.key][1],
            group=m.group,
            higher_is_better=m.higher_is_better,
        )
        for m in cmp.METRICS
    ]


def _groups() -> list[CompareGroupOut]:
    return [CompareGroupOut(key=k, label=label, scored=scored) for k, label, scored in cmp.GROUPS]


def _row_out(row: cmp.Row) -> CompareRowOut:
    return CompareRowOut(
        ticker=row.ticker,
        name=row.name,
        type="etf" if row.type == "etf" else "stock",
        sector=row.sector,
        industry=row.industry,
        as_of=row.as_of,
        values=row.values,
        na=row.na,
        percentiles=row.percentiles,
        scores=row.scores,
    )


def _symbols(raw: str | list[str]) -> list[str]:
    items = raw.split(",") if isinstance(raw, str) else raw
    out: list[str] = []
    for item in items:
        if not item.strip():
            continue
        try:
            symbol = cd.normalize_symbol(item)
        except cd.InvalidSymbol as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if symbol not in out:
            out.append(symbol)
    return out


@router.get("/companies/{ticker}/peers", response_model=PeersOut, summary="Pares (módulo H)")
def peers(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> PeersOut:
    inst = _resolve(session, providers, ticker, now)
    warnings = _ensure_prices(session, providers, inst, now)
    warnings += cd.ensure_fundamentals(session, providers, inst, now).warnings
    warnings += pr.ensure_profile(session, providers, inst, now)
    warnings += pr.ensure_peers(session, providers, inst, now)

    profile = session.get(CompanyProfile, inst.id)
    sector = sector_for(profile.industry, profile.sic) if profile else None
    etf = SECTOR_ETFS.get(sector) if sector else None
    if etf is not None:  # para el rendimiento relativo contra el sector
        try:
            cd.ensure_prices(
                session, providers, cd.ensure_instrument(session, providers, etf, now), now
            )
        except (cd.NoData, AllProvidersFailed):
            warnings.append(f"Sin precios del ETF sectorial {etf}")

    symbols = pr.peer_symbols(session, inst)
    company = cmp.snapshot_row(session, inst)
    cached, pending = cmp.cached_rows(session, symbols, now)
    rows = [cached[s] for s in symbols if s in cached]
    if company is not None:
        cmp.apply_stats([company, *rows])
    source: Literal["proveedor", "manual"] | None = None
    if symbols:
        source = "manual" if pr.is_manual(session, inst) else "proveedor"
    if inst.type == "etf":
        warnings.append("Los ETF no tienen pares: compáralos en el comparador")
    return PeersOut(
        ticker=inst.symbol,
        sector=sector,
        industry=(industry_label(profile.industry) or profile.sic_description) if profile else None,
        sector_etf=etf,
        source=source,
        peers=symbols,
        metrics=_metrics(),
        groups=_groups(),
        company=_row_out(company) if company else None,
        rows=[_row_out(r) for r in rows],
        median=cmp.peer_median(rows),
        pending=pending,
        warnings=warnings,
    )


@router.put("/companies/{ticker}/peers", response_model=list[str], summary="Lista manual de pares")
def set_peers(
    ticker: TickerPath, body: PeersIn, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> list[str]:
    inst = _resolve(session, providers, ticker, now)
    return pr.set_manual_peers(session, inst, _symbols(body.symbols))


@router.delete(
    "/companies/{ticker}/peers",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Vuelve a los pares del proveedor",
)
def reset_peers(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> None:
    pr.reset_peers(session, _resolve(session, providers, ticker, now))


@router.post(
    "/compare/load/{ticker}", response_model=LoadOut, summary="Carga los datos de un ticker"
)
def load(ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep) -> LoadOut:
    """Descarga lo que falte (precios, fundamentales, industria) y guarda su snapshot."""
    try:
        symbol = cd.normalize_symbol(ticker)
    except cd.InvalidSymbol as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        row, warnings = cmp.load_company(session, providers, symbol, now)
    except cd.NoData as exc:
        return LoadOut(ticker=symbol, ok=False, error=str(exc), warnings=[])
    if row is None:
        return LoadOut(ticker=symbol, ok=False, error="sin precios", warnings=warnings)
    return LoadOut(ticker=symbol, ok=True, error=None, warnings=warnings)


@router.get("/compare", response_model=CompareOut, summary="Comparador libre (2–5 tickers)")
def compare(
    session: SessionDep,
    now: NowDep,
    tickers: Annotated[str, Query(description="Tickers separados por coma")],
) -> CompareOut:
    symbols = _symbols(tickers)
    if not 1 <= len(symbols) <= cmp.MAX_COMPARE:
        raise HTTPException(status_code=422, detail="Compara de 1 a 5 tickers")
    cached, pending = cmp.cached_rows(session, symbols, now)
    rows = [cached[s] for s in symbols if s in cached]
    cmp.apply_stats(rows)
    return CompareOut(
        tickers=symbols,
        metrics=_metrics(),
        groups=_groups(),
        rows=[_row_out(r) for r in rows],
        pending=pending,
    )


@router.get(
    "/compare/performance", response_model=PerformanceOut, summary="Rendimiento en base 100"
)
def performance(
    session: SessionDep,
    tickers: Annotated[str, Query(description="Tickers separados por coma")],
    range_: Annotated[Literal["6M", "1A", "3A", "5A"], Query(alias="range")] = "1A",
) -> PerformanceOut:
    symbols = _symbols(tickers)
    if not 1 <= len(symbols) <= 20:
        raise HTTPException(status_code=422, detail="Entre 1 y 20 tickers")
    perf = cmp.relative_performance(session, symbols, range_)
    return PerformanceOut(
        range=range_,
        dates=perf.dates,
        series=[PerformanceSeriesOut(ticker=t, values=v) for t, v in perf.series.items()],
        missing=perf.missing,
    )
