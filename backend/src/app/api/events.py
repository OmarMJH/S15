"""Analistas, insiders, eventos y noticias (módulos J y K, PLAN.md 1.12 y 1.13).

Cada endpoint revisa solo los datasets que muestra (`services.events`) y responde con lo
guardado; si un proveedor falla, lo dice en `warnings` y sirve lo último que tenga.
"""

import re
from collections import defaultdict
from dataclasses import asdict
from datetime import date, timedelta
from typing import Annotated, Literal

import pandas as pd
from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.news import MIN_NEWS, Scored, by_day, market_day, window
from app.api.companies import RANGE_OFFSETS, _ensure_prices, _resolve, _source
from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.schemas import (
    AnalystsOut,
    ChartEventOut,
    ChartEventsOut,
    DividendYearOut,
    EstimateOut,
    EventOut,
    EventsOut,
    HolderOut,
    InsiderMonthOut,
    InsiderTradeOut,
    NewsItemOut,
    NewsOut,
    NewsSentimentOut,
    OwnershipOut,
    OwnershipSummaryOut,
    PriceTargetOut,
    RecommendationOut,
    SentimentDayOut,
    SentimentWindowOut,
    ShortInterestOut,
    SurpriseOut,
)
from app.db.models import (
    AnalystRecommendation,
    CalendarEvent,
    CorporateAction,
    Earnings,
    Estimate,
    Financial,
    InsiderRoster,
    InsiderTransaction,
    InstitutionalHolding,
    Instrument,
    News,
    OwnershipSummary,
    PriceTarget,
    ShortInterest,
)
from app.services import events as ev
from app.services import sentiment
from app.services.readers import load_dividends, load_prices

router = APIRouter(prefix="/companies/{ticker}", tags=["analistas y eventos"])

TickerPath = Annotated[str, "Ticker de la acción"]
NA_ETF = "Los ETF no tienen analistas, insiders ni reportes trimestrales"

ESTIMATE_LABELS = {
    "0q": "Trimestre actual",
    "+1q": "Próximo trimestre",
    "0y": "Año fiscal actual",
    "+1y": "Próximo año fiscal",
}
# Códigos del Formulario 4 de la SEC.
INSIDER_CODES = {
    "P": "Compra en mercado",
    "S": "Venta en mercado",
    "A": "Otorgamiento",
    "M": "Ejercicio de opciones",
    "X": "Ejercicio de opciones",
    "C": "Conversión",
    "F": "Retención de impuestos",
    "G": "Regalo",
    "D": "Entrega al emisor",
    "J": "Otra",
    "W": "Herencia",
    "I": "Discrecional",
    "L": "Adquisición menor",
    "K": "Swap",
    "E": "Vencimiento de derivado",
    "H": "Vencimiento de derivado",
    "O": "Ejercicio fuera del dinero",
    "U": "Oferta pública de compra",
    "Z": "Fideicomiso de voto",
}
INSIDER_LIMIT = 200
NEWS_LIMIT = 60
NEWS_DAYS = timedelta(days=30)


SUFFIXES = frozenset({"JR", "SR", "II", "III", "IV"})


def name_key(name: str) -> tuple[str, frozenset[str]]:
    """Apellido y nombres de pila sin iniciales, puntuación ni sufijos.

    Finnhub y Yahoo escriben distinto al mismo insider ("Kress Colette" / "KRESS COLETTE M.",
    "HUANG JEN HSUN" / "HUANG JEN-HSUN"); ambos van como APELLIDO NOMBRES (formato SEC).
    """
    tokens = [t for t in re.sub(r"[^A-ZÁÉÍÓÚÑ]+", " ", name.upper()).split() if t not in SUFFIXES]
    if not tokens:
        return "", frozenset()
    return tokens[0], frozenset(t for t in tokens[1:] if len(t) > 1)


def match_title(name: str, roster: list[tuple[str, frozenset[str], str | None]]) -> str | None:
    """Cargo del roster con el mismo apellido y algún nombre de pila en común."""
    last, given = name_key(name)
    for r_last, r_given, position in roster:
        if r_last == last and (given & r_given or not given or not r_given):
            return position
    return None


def _price(session: Session, inst: Instrument) -> float | None:
    prices = load_prices(session, inst.id)
    return None if prices.empty else float(prices["close"].iloc[-1])


def _latest_as_of(
    session: Session, model: type[PriceTarget] | type[Estimate], inst_id: int
) -> date | None:
    return session.scalar(
        select(model.as_of).where(model.instrument_id == inst_id).order_by(model.as_of.desc())
    )


# --- Analistas ---------------------------------------------------------------------------


@router.get("/analysts", response_model=AnalystsOut, summary="Analistas (módulo J)")
def analysts(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> AnalystsOut:
    inst = _resolve(session, providers, ticker, now)
    warnings = _ensure_prices(session, providers, inst, now)
    outcomes = ev.refresh(session, providers, inst, now, (ev.ANALYSTS, ev.ESTIMATES))
    warnings += ev.warnings(outcomes)
    sources = [_source(session, inst.id, ev.ANALYSTS), _source(session, inst.id, ev.ESTIMATES)]
    if inst.type == "etf":
        return AnalystsOut(
            ticker=inst.symbol,
            available=False,
            note=NA_ETF,
            price=None,
            recommendations=[],
            price_target=None,
            surprises=[],
            estimates_as_of=None,
            estimates=[],
            sources=sources,
            warnings=warnings,
        )
    price = _price(session, inst)
    recs = session.scalars(
        select(AnalystRecommendation)
        .where(AnalystRecommendation.instrument_id == inst.id)
        .order_by(AnalystRecommendation.period.desc())
        .limit(12)
    ).all()
    target_day = _latest_as_of(session, PriceTarget, inst.id)
    target = session.get(PriceTarget, (inst.id, target_day)) if target_day else None
    surprises = session.scalars(
        select(Earnings)
        .where(Earnings.instrument_id == inst.id)
        .order_by(Earnings.period_end.desc())
        .limit(8)
    ).all()
    est_day = _latest_as_of(session, Estimate, inst.id)
    estimates = (
        session.scalars(
            select(Estimate).where(Estimate.instrument_id == inst.id, Estimate.as_of == est_day)
        ).all()
        if est_day
        else []
    )
    order = list(ESTIMATE_LABELS)
    return AnalystsOut(
        ticker=inst.symbol,
        available=True,
        note=None,
        price=price,
        recommendations=[
            RecommendationOut(
                period=r.period,
                strong_buy=r.strong_buy,
                buy=r.buy,
                hold=r.hold,
                sell=r.sell,
                strong_sell=r.strong_sell,
            )
            for r in reversed(recs)
        ],
        price_target=PriceTargetOut(
            as_of=target.as_of,
            low=target.low,
            mean=target.mean,
            median=target.median,
            high=target.high,
            analysts=target.analysts,
            upside_mean=target.mean / price - 1 if target.mean and price else None,
        )
        if target
        else None,
        surprises=[
            SurpriseOut(
                period_end=s.period_end,
                fiscal_year=s.fiscal_year,
                fiscal_quarter=s.fiscal_quarter,
                report_date=s.report_date,
                eps_actual=s.eps_actual,
                eps_estimate=s.eps_estimate,
                surprise_pct=s.surprise_pct / 100 if s.surprise_pct is not None else None,
            )
            for s in reversed(surprises)
        ],
        estimates_as_of=est_day,
        estimates=[
            EstimateOut(
                period=e.period,
                label=ESTIMATE_LABELS.get(e.period, e.period),
                eps_avg=e.eps_avg,
                eps_low=e.eps_low,
                eps_high=e.eps_high,
                eps_year_ago=e.eps_year_ago,
                eps_growth=e.eps_growth,
                eps_analysts=e.eps_analysts,
                revenue_avg=e.revenue_avg,
                revenue_low=e.revenue_low,
                revenue_high=e.revenue_high,
                revenue_growth=e.revenue_growth,
                revenue_analysts=e.revenue_analysts,
                trend=e.trend,
                revisions=e.revisions,
            )
            for e in sorted(
                estimates, key=lambda e: order.index(e.period) if e.period in order else 9
            )
        ],
        sources=sources,
        warnings=warnings,
    )


# --- Insiders, institucionales y short interest -------------------------------------------


def insider_months(
    trades: list[InsiderTransaction], months: int, today: date
) -> list[InsiderMonthOut]:
    """Compras y ventas en mercado (P y S, sin derivados) por mes; incluye meses en cero."""
    first = (pd.Timestamp(today).to_period("M") - (months - 1)).to_timestamp().date()
    totals: dict[date, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for t in trades:
        day = t.transaction_date or t.filing_date
        if t.derivative or t.value is None or day < first or t.code not in ("P", "S"):
            continue
        totals[day.replace(day=1)][0 if t.code == "P" else 1] += t.value
    out = []
    for period in pd.period_range(first, periods=months, freq="M"):
        month = period.to_timestamp().date()
        bought, sold = totals.get(month, [0.0, 0.0])
        out.append(InsiderMonthOut(month=month, bought=bought, sold=sold, net=bought - sold))
    return out


@router.get("/ownership", response_model=OwnershipOut, summary="Insiders e institucionales")
def ownership(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> OwnershipOut:
    inst = _resolve(session, providers, ticker, now)
    outcomes = ev.refresh(session, providers, inst, now, (ev.INSIDERS, ev.OWNERSHIP, ev.ESTIMATES))
    warnings = ev.warnings(outcomes)
    sources = [
        _source(session, inst.id, ev.INSIDERS),
        _source(session, inst.id, ev.OWNERSHIP),
        _source(session, inst.id, ev.ESTIMATES),
    ]
    if inst.type == "etf":
        return OwnershipOut(
            ticker=inst.symbol,
            available=False,
            note=NA_ETF,
            insiders=[],
            insider_months=[],
            summary=None,
            holders=[],
            short_interest=[],
            sources=sources,
            warnings=warnings,
        )
    since = now.date() - timedelta(days=730)
    trades = session.scalars(
        select(InsiderTransaction)
        .where(InsiderTransaction.instrument_id == inst.id, InsiderTransaction.filing_date >= since)
        .order_by(InsiderTransaction.filing_date.desc(), InsiderTransaction.transaction_date.desc())
    ).all()
    roster = [
        (*name_key(r.name), r.position)
        for r in session.scalars(
            select(InsiderRoster).where(InsiderRoster.instrument_id == inst.id)
        )
    ]
    summary = session.scalars(
        select(OwnershipSummary)
        .where(OwnershipSummary.instrument_id == inst.id)
        .order_by(OwnershipSummary.as_of.desc())
    ).first()
    report = session.scalar(
        select(InstitutionalHolding.report_date)
        .where(InstitutionalHolding.instrument_id == inst.id)
        .order_by(InstitutionalHolding.report_date.desc())
    )
    holders = (
        session.scalars(
            select(InstitutionalHolding)
            .where(
                InstitutionalHolding.instrument_id == inst.id,
                InstitutionalHolding.report_date == report,
            )
            .order_by(InstitutionalHolding.value.desc().nulls_last())
        ).all()
        if report
        else []
    )
    shorts = session.scalars(
        select(ShortInterest)
        .where(ShortInterest.instrument_id == inst.id)
        .order_by(ShortInterest.settlement_date)
    ).all()
    return OwnershipOut(
        ticker=inst.symbol,
        available=True,
        note=None,
        insiders=[
            InsiderTradeOut(
                filing_date=t.filing_date,
                transaction_date=t.transaction_date,
                name=t.name,
                title=match_title(t.name, roster),
                code=t.code,
                code_label=INSIDER_CODES.get(t.code, t.code),
                shares=t.shares,
                price=t.price,
                value=t.value,
                shares_after=t.shares_after,
                derivative=t.derivative,
            )
            for t in trades[:INSIDER_LIMIT]
        ],
        insider_months=insider_months(list(trades), 24, now.date()),
        summary=OwnershipSummaryOut(
            as_of=summary.as_of,
            insiders_pct=summary.insiders_pct,
            institutions_pct=summary.institutions_pct,
            institutions_float_pct=summary.institutions_float_pct,
            institutions_count=summary.institutions_count,
        )
        if summary
        else None,
        holders=[
            HolderOut(
                holder=h.holder,
                report_date=h.report_date,
                shares=h.shares,
                value=h.value,
                pct_outstanding=h.pct_outstanding,
                change=h.change,
            )
            for h in holders
        ],
        short_interest=[
            ShortInterestOut(
                settlement_date=s.settlement_date,
                short_shares=s.short_shares,
                pct_float=s.pct_float,
                days_to_cover=s.days_to_cover,
            )
            for s in shorts
        ],
        sources=sources,
        warnings=warnings,
    )


# --- Eventos ------------------------------------------------------------------------------

HOURS = {"bmo": "antes de la apertura", "amc": "después del cierre", "dmh": "durante la sesión"}


def _usd(value: float | None) -> str | None:
    return None if value is None else f"${value:,.2f}"


def _event(e: CalendarEvent) -> EventOut:
    d = e.details or {}
    kind: Literal["earnings", "ex_dividend", "dividend_payment"]
    if e.type == "earnings":
        parts = []
        if d.get("fiscal_quarter") and d.get("fiscal_year"):
            parts.append(f"T{d['fiscal_quarter']} {d['fiscal_year']}")
        if d.get("hour") in HOURS:
            parts.append(HOURS[d["hour"]])
        if d.get("eps_actual") is not None:
            parts.append(
                f"EPS {_usd(d['eps_actual'])} vs. {_usd(d.get('eps_estimate')) or '—'} estimado"
            )
        elif d.get("eps_estimate") is not None:
            parts.append(f"EPS estimado {_usd(d['eps_estimate'])}")
        kind, label, detail = "earnings", "Reporte de resultados", " · ".join(parts) or None
    elif e.type == "ex_dividend":
        amount = _usd(d.get("amount"))
        kind, label, detail = (
            "ex_dividend",
            "Ex-dividendo",
            f"{amount} por acción" if amount else None,
        )
    else:
        kind, label, detail = "dividend_payment", "Pago de dividendo", None
    return EventOut(date=e.date, type=kind, label=label, detail=detail)


def dividends_by_year(dividends: pd.Series, today: date, years: int = 10) -> list[DividendYearOut]:
    """DPS por año calendario (suma de los dividendos pagados) y su crecimiento."""
    totals: dict[int, list[float]] = {}
    for day, amount in zip(pd.DatetimeIndex(dividends.index), dividends.to_numpy(), strict=True):
        entry = totals.setdefault(day.year, [0.0, 0.0])
        entry[0] += float(amount)
        entry[1] += 1
    out: list[DividendYearOut] = []
    prev: float | None = None
    for year in sorted(totals):
        dps, count = totals[year]
        partial = year == today.year
        growth = dps / prev - 1 if prev and not partial else None
        out.append(
            DividendYearOut(year=year, dps=dps, payments=int(count), growth=growth, partial=partial)
        )
        prev = dps
    return out[-years:]


@router.get("/events", response_model=EventsOut, summary="Eventos (módulo K)")
def events(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> EventsOut:
    inst = _resolve(session, providers, ticker, now)
    outcomes = ev.refresh(session, providers, inst, now, (ev.CALENDAR, ev.ESTIMATES))
    today = now.date()
    calendar = session.scalars(
        select(CalendarEvent)
        .where(CalendarEvent.instrument_id == inst.id)
        .order_by(CalendarEvent.date)
    ).all()
    upcoming = [_event(e) for e in calendar if e.date >= today]
    recent = [
        _event(e)
        for e in calendar
        if today - timedelta(days=365) <= e.date < today and e.type == "earnings"
    ]
    dividends = load_dividends(session, inst.id)
    last_year = dividends.loc[pd.Timestamp(today - timedelta(days=365)) :]
    for day, amount in zip(pd.DatetimeIndex(last_year.index), last_year.to_numpy(), strict=True):
        recent.append(
            EventOut(
                date=day.date(),
                type="dividend",
                label="Dividendo",
                detail=f"{_usd(float(amount))} por acción",
            )
        )
    splits = session.execute(
        select(CorporateAction.date, CorporateAction.value).where(
            CorporateAction.instrument_id == inst.id,
            CorporateAction.type == "split",
            CorporateAction.date >= today - timedelta(days=5 * 365),
        )
    )
    for split_day, factor in splits:
        ratio = f"{factor:g}:1" if factor >= 1 else f"1:{1 / factor:g}"
        recent.append(EventOut(date=split_day, type="split", label="Split", detail=ratio))
    recent = sorted(
        {(e.date, e.type): e for e in recent}.values(), key=lambda e: e.date, reverse=True
    )
    return EventsOut(
        ticker=inst.symbol,
        upcoming=upcoming,
        recent=recent[:15],
        dividends_by_year=dividends_by_year(dividends, today),
        sources=[_source(session, inst.id, ev.CALENDAR), _source(session, inst.id, "prices")],
        warnings=ev.warnings(outcomes),
    )


# --- Noticias -----------------------------------------------------------------------------


@router.get("/news", response_model=NewsOut, summary="Noticias de los últimos 30 días")
def news(
    ticker: TickerPath,
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
    only_mentions: Annotated[
        bool, Query(description="Solo los titulares que mencionan a la empresa")
    ] = False,
) -> NewsOut:
    inst = _resolve(session, providers, ticker, now)
    outcomes = ev.refresh(session, providers, inst, now, (ev.NEWS,))
    scoring = sentiment.score_pending(session, inst, providers.sentiment, now)
    matcher = sentiment.matcher_for(inst)
    rows = session.scalars(
        select(News)
        .where(News.instrument_id == inst.id, News.published_at >= now - NEWS_DAYS)
        .order_by(News.published_at.desc())
    ).all()
    mentions = [matcher.mentions(n.headline) for n in rows]
    scored = [
        Scored(n.published_at, n.sentiment, n.sentiment_score, m)  # type: ignore[arg-type]
        for n, m in zip(rows, mentions, strict=True)
    ]
    shown = [(n, m) for n, m in zip(rows, mentions, strict=True) if m or not only_mentions]
    last_day = market_day(now)
    unscored = sum(n.sentiment is None for n in rows)
    return NewsOut(
        ticker=inst.symbol,
        items=[
            NewsItemOut(
                published_at=n.published_at,
                headline=n.headline,
                summary=n.summary,
                publisher=n.publisher,
                url=n.url,
                sentiment=n.sentiment,
                sentiment_score=n.sentiment_score,
                mentions=m,
            )
            for n, m in shown[:NEWS_LIMIT]
        ],
        sentiment=NewsSentimentOut(
            model=providers.sentiment.name,
            note=scoring.warning if unscored else None,
            names=matcher.names,
            min_news=MIN_NEWS,
            total=len(rows),
            mentioning=sum(mentions),
            unscored=unscored,
            week=SentimentWindowOut(days=7, **asdict(window(scored, last_day, 7))),
            month=SentimentWindowOut(days=30, **asdict(window(scored, last_day, 30))),
            daily=[
                SentimentDayOut(date=day, **asdict(t)) for day, t in by_day(scored, last_day, 30)
            ],
        ),
        sources=[_source(session, inst.id, ev.NEWS)],
        warnings=ev.warnings(outcomes),
    )


# --- Marcadores de la gráfica (2.8) -------------------------------------------------------

FILING_AFTER_EARNINGS = timedelta(days=30)


def _usd_short(value: float) -> str:
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= size:
            return f"${value / size:.1f} {suffix}"
    return f"${value:,.0f}"


@router.get(
    "/chart-events", response_model=ChartEventsOut, summary="Eventos para marcar en la gráfica"
)
def chart_events(
    ticker: TickerPath,
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
    range_: Annotated[Literal["1M", "6M", "YTD", "1A", "5A", "MAX"], Query(alias="range")] = "1A",
) -> ChartEventsOut:
    """Resultados, dividendos, splits y compras o ventas de insiders del rango de la gráfica.

    Las fechas de reporte exactas vienen del calendario (solo hay historia reciente); para los
    trimestres anteriores se marca la presentación del 10-Q o 10-K, que suele llegar el mismo
    día del reporte o pocas semanas después.
    """
    inst = _resolve(session, providers, ticker, now)
    outcomes = ev.refresh(session, providers, inst, now, (ev.CALENDAR, ev.INSIDERS))
    prices = load_prices(session, inst.id)
    if prices.empty:
        return ChartEventsOut(ticker=inst.symbol, events=[], warnings=ev.warnings(outcomes))
    last = prices.index[-1]
    offset = RANGE_OFFSETS.get(range_)
    if range_ == "YTD":
        start = date(last.year, 1, 1)
    elif offset is None:
        start = prices.index[0].date()
    else:
        start = (last - offset).date()
    end = last.date()
    out: list[ChartEventOut] = []

    earnings_days = []
    for e in session.scalars(
        select(CalendarEvent).where(
            CalendarEvent.instrument_id == inst.id,
            CalendarEvent.type == "earnings",
            CalendarEvent.date >= start,
            CalendarEvent.date <= end,
        )
    ):
        shown = _event(e)
        earnings_days.append(e.date)
        out.append(
            ChartEventOut(date=e.date, type="earnings", label="Resultados", detail=shown.detail)
        )
    filings = session.execute(
        select(Financial.period_type, Financial.period_end, func.min(Financial.filed))
        .where(
            Financial.instrument_id == inst.id,
            Financial.period_type.in_(("Q", "FY")),
            Financial.filed >= start,
            Financial.filed <= end,
        )
        .group_by(Financial.period_type, Financial.period_end)
    ).all()
    seen: set[date] = set()
    for kind, period_end, filed in sorted(
        ((k, pe, f) for k, pe, f in filings if f is not None), key=lambda r: r[2]
    ):
        if filed in seen:
            continue
        if any(timedelta(0) <= filed - d <= FILING_AFTER_EARNINGS for d in earnings_days):
            continue  # ya está el reporte exacto
        seen.add(filed)
        form = "10-K" if kind == "FY" else "10-Q"
        out.append(
            ChartEventOut(
                date=filed,
                type="filing",
                label=f"Resultados ({form})",
                detail=f"Periodo al {period_end.isoformat()}",
            )
        )

    for day, kind_, value in session.execute(
        select(CorporateAction.date, CorporateAction.type, CorporateAction.value).where(
            CorporateAction.instrument_id == inst.id,
            CorporateAction.date >= start,
            CorporateAction.date <= end,
        )
    ):
        if kind_ == "split":
            ratio = f"{value:g}:1" if value >= 1 else f"1:{1 / value:g}"
            out.append(ChartEventOut(date=day, type="split", label="Split", detail=ratio))
        else:
            out.append(
                ChartEventOut(
                    date=day, type="dividend", label="Dividendo", detail=f"{_usd(value)} por acción"
                )
            )

    trades: dict[tuple[date, str], list[InsiderTransaction]] = defaultdict(list)
    for t in session.scalars(
        select(InsiderTransaction).where(
            InsiderTransaction.instrument_id == inst.id,
            InsiderTransaction.code.in_(("P", "S")),
            InsiderTransaction.derivative.is_(False),
        )
    ):
        day = t.transaction_date or t.filing_date
        if start <= day <= end and t.value:
            trades[(day, t.code)].append(t)
    for (day, code), group in trades.items():
        total = sum(t.value or 0.0 for t in group)
        names = sorted({t.name for t in group})
        out.append(
            ChartEventOut(
                date=day,
                type="insider_buy" if code == "P" else "insider_sell",
                label=f"Insiders {'compran' if code == 'P' else 'venden'} {_usd_short(total)}",
                detail=", ".join(names[:3])
                + (f" y {len(names) - 3} más" if len(names) > 3 else ""),
            )
        )
    out.sort(key=lambda e: (e.date, e.type))
    return ChartEventsOut(ticker=inst.symbol, events=out, warnings=ev.warnings(outcomes))
