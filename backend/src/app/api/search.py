"""Búsqueda por ticker o nombre sobre el catálogo de la SEC (D15)."""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import case, func, or_, select

from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.schemas import SearchOut, SearchResult
from app.db.models import Instrument, TickerCatalog
from app.services.company_data import ensure_catalog

router = APIRouter(tags=["búsqueda"])


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/search", response_model=SearchOut, summary="Buscar empresas por ticker o nombre")
def search(
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
    q: Annotated[str, Query(min_length=1, max_length=50)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> SearchOut:
    warning = ensure_catalog(session, providers, now)
    term = q.strip()
    upper = term.upper().replace(".", "-")
    like_prefix = f"{_escape(upper)}%"
    like_name = f"%{_escape(term)}%"

    rank = case(
        (TickerCatalog.ticker == upper, 0),
        (TickerCatalog.ticker.like(like_prefix, escape="\\"), 1),
        else_=2,
    )
    catalog = session.execute(
        select(TickerCatalog)
        .where(
            or_(
                TickerCatalog.ticker.like(like_prefix, escape="\\"),
                TickerCatalog.name.ilike(like_name, escape="\\"),
            )
        )
        .order_by(rank, func.length(TickerCatalog.ticker), TickerCatalog.ticker)
        .limit(limit)
    ).scalars()
    results = [
        SearchResult(ticker=c.ticker, name=c.name, exchange=c.exchange, cik=c.cik) for c in catalog
    ]

    # Instrumentos fuera del catálogo de la SEC (ETFs, o el catálogo aún no se carga).
    seen = {r.ticker for r in results}
    extra = session.execute(
        select(Instrument)
        .where(
            or_(
                Instrument.symbol.like(like_prefix, escape="\\"),
                Instrument.name.ilike(like_name, escape="\\"),
            )
        )
        .order_by(Instrument.symbol)
        .limit(limit)
    ).scalars()
    for inst in extra:
        if inst.symbol not in seen and len(results) < limit:
            results.append(
                SearchResult(
                    ticker=inst.symbol, name=inst.name, exchange=inst.exchange, cik=inst.cik
                )
            )
    return SearchOut(results=results, warning=warning)
