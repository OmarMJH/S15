"""Análisis del portafolio: rendimiento, asignación, riesgo y dividendos (PLAN.md 1.15).

Solo lee lo guardado. Con un portafolio vacío, las dos respuestas son nulas.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, timedelta

import pandas as pd
from fastapi import APIRouter
from sqlalchemy import select

from app.analytics import portfolio as pf
from app.analytics import risk
from app.api.deps import NowDep, SessionDep
from app.api.portfolio import position_out
from app.api.schemas import (
    AllocationOut,
    CorrelationsOut,
    DividendMonthOut,
    DividendRowOut,
    DividendTickerOut,
    MetricOut,
    PortfolioAnalysisOut,
    PortfolioDividendsOut,
    PortfolioPeriods,
    PortfolioRiskOut,
    PortfolioSeriesOut,
    PositionOut,
    RiskColumnOut,
    UpcomingDividendOut,
)
from app.db.models import CalendarEvent, Instrument
from app.services import company_data as cd
from app.services import portfolio as svc
from app.services.macro import RISK_FREE_SHORT
from app.services.ratios import dps_ttm
from app.services.readers import load_macro

router = APIRouter(prefix="/portfolio", tags=["portafolio"])

MIN_SESSIONS = 60
MAX_CORRELATIONS = 12
NO_SECTOR = "Sin sector"
CASH = "Efectivo"
NA_FEW = f"menos de {MIN_SESSIONS} sesiones"
NA_YEAR = "menos de un año de historia"


def _list(series: pd.Series) -> list[float | None]:
    return [None if pd.isna(v) else float(v) for v in series.to_numpy()]


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole > 0 else None


def _open_positions(state: svc.State, total: float) -> list[PositionOut]:
    rows = [position_out(state, p, total) for p in state.ledger.positions.values()]
    return sorted((r for r in rows if r.quantity > 0), key=lambda r: -r.value)


# --- Rendimiento -------------------------------------------------------------------------


def _series(state: svc.State, benchmark: pd.Series) -> PortfolioSeriesOut:
    index, history = state.index, state.history
    net = (history["contributions"] - history["withdrawals"]).cumsum()
    return PortfolioSeriesOut(
        dates=[d.date() for d in index.index],
        portfolio=[float(v) for v in index.to_numpy()],
        benchmark=_list(benchmark),
        value=_list(history["value"].reindex(index.index)),
        contributed=_list(net.reindex(index.index)),
    )


def _periods(series: pd.Series) -> dict[str, float | None]:
    clean = series.dropna()
    since = float(clean.iloc[-1] / clean.iloc[0] - 1) if len(clean) > 1 else None
    return {**risk.period_returns(clean), "START": since}


# --- Asignación --------------------------------------------------------------------------


def _allocation(
    positions: Sequence[PositionOut], cash: float, total: float
) -> tuple[list[AllocationOut], list[AllocationOut]]:
    """Por sector y por posición; el efectivo siempre va al final."""

    def weight(value: float) -> float:
        return value / total if total > 0 else 0.0

    groups: dict[str, list[PositionOut]] = defaultdict(list)
    for p in positions:
        groups[p.sector or NO_SECTOR].append(p)
    sectors = []
    for label, members in groups.items():
        value = sum(p.value for p in members)
        sectors.append(
            AllocationOut(
                label=label,
                kind="sector",
                value=value,
                weight=weight(value),
                tickers=[p.ticker for p in members],
            )
        )
    sectors.sort(key=lambda s: -s.value)
    rows = [
        AllocationOut(
            label=p.ticker,
            kind="position",
            name=p.name,
            value=p.value,
            weight=weight(p.value),
            tickers=[p.ticker],
        )
        for p in positions
    ]
    if cash > 0:
        free = AllocationOut(label=CASH, kind="cash", value=cash, weight=weight(cash), tickers=[])
        sectors.append(free)
        rows.append(free)
    return sectors, rows


# --- Riesgo ------------------------------------------------------------------------------


def _risk_column(returns: pd.Series, market: pd.Series, rate: pd.Series) -> RiskColumnOut:
    """Métricas de una serie diaria. `market`: rendimientos del benchmark; `rate`: FRED, en %."""
    returns = returns.dropna()
    since = returns.index[0].date() if len(returns) else None
    keys = (
        "return",
        "volatility",
        "sharpe",
        "sortino",
        "beta",
        "alpha",
        "max_drawdown",
        "var_95",
        "cvar_95",
        "correlation",
    )
    if len(returns) < MIN_SESSIONS:
        na = {k: MetricOut(value=None, na_reason=NA_FEW) for k in keys}
        return RiskColumnOut(since=since, sessions=len(returns), metrics=na)

    rf: pd.Series | float = 0.0
    rf_annual = 0.0
    if not rate.empty:
        rf = risk.daily_risk_free(rate, returns.index)
        rf_annual = float(rf.mean()) * risk.TRADING_DAYS
    growth = pf.index_of(returns)
    beta = risk.returns_beta(returns, market, min_observations=MIN_SESSIONS)
    drawdown = risk.max_drawdown(growth)
    # Con menos de un año, anualizar exageraría unas cuantas semanas buenas o malas.
    full_year = len(returns) >= risk.TRADING_DAYS - 2
    values: dict[str, float | None] = {
        "return": float(growth.iloc[-1]) / 100 - 1,
        "volatility": risk.annualized_volatility(returns),
        "sharpe": risk.sharpe(returns, rf),
        "sortino": risk.sortino(returns, rf),
        "beta": beta,
        "alpha": risk.jensen_alpha(
            risk.annualized_return(returns),
            risk.annualized_return(market.reindex(returns.index)),
            rf_annual,
            beta,
        )
        if full_year
        else None,
        "max_drawdown": drawdown.value if drawdown else None,
        "var_95": risk.value_at_risk(returns),
        "cvar_95": risk.conditional_value_at_risk(returns),
        "correlation": risk.correlation(returns, market),
    }
    reasons = {"alpha": NA_YEAR} if not full_year else {}
    return RiskColumnOut(
        since=since,
        sessions=len(returns),
        metrics={
            k: MetricOut(
                value=v, na_reason=None if v is not None else reasons.get(k, "no se puede calcular")
            )
            for k, v in values.items()
        },
    )


def _risk(
    state: svc.State,
    positions: Sequence[PositionOut],
    prices: pd.DataFrame,
    market: pd.Series,
    rate: pd.Series,
) -> PortfolioRiskOut:
    """`prices`: cierres con dividendos de las posiciones abiertas, en las sesiones de `market`."""
    sessions = market.index
    history = state.history["ret"]
    history = history[history.index.isin(sessions)]
    weights = {p.ticker: p.weight for p in positions if p.weight and p.ticker in prices.columns}
    current = None
    short: list[str] = []
    if weights:
        mix = pf.constant_mix_returns(prices, weights)
        current = _risk_column(mix[mix.index.isin(sessions)], market, rate)
        short = [t for t in weights if prices[t].first_valid_index() != prices.index[0]]
    return PortfolioRiskOut(
        history=_risk_column(history, market, rate),
        current=current,
        benchmark=_risk_column(market, market, rate),
        short_history=short,
        risk_free_note=None
        if not rate.empty
        else "Sin tasa libre de riesgo: Sharpe, Sortino y alfa usan R_f = 0",
    )


def _correlations(positions: Sequence[PositionOut], prices: pd.DataFrame) -> CorrelationsOut | None:
    tickers = [p.ticker for p in positions if p.ticker in prices.columns][:MAX_CORRELATIONS]
    if len(tickers) < 2:
        return None
    returns = prices[tickers].pct_change(fill_method=None)
    matrix = returns.corr(min_periods=MIN_SESSIONS)
    return CorrelationsOut(tickers=tickers, matrix=[_list(matrix[t]) for t in tickers])


@router.get(
    "/analysis",
    response_model=PortfolioAnalysisOut | None,
    summary="Rendimiento contra el S&P 500, asignación y riesgo del portafolio",
)
def analysis(session: SessionDep) -> PortfolioAnalysisOut | None:
    state = svc.load_state(session)
    if state.history.empty:
        return None
    last = state.last_session or state.history.index[-1]
    symbols = [*state.open_symbols, cd.BENCHMARK]
    since = last.date() - timedelta(days=400)
    adjusted = svc.load_closes(session, symbols, since, adjusted=True)
    if cd.BENCHMARK in adjusted.columns:
        bench = adjusted[cd.BENCHMARK].dropna().iloc[-risk.TRADING_DAYS - 1 :]
    else:
        bench = pd.Series(dtype="float64", index=pd.DatetimeIndex([]))
    market = risk.daily_returns(bench)
    prices = adjusted.reindex(bench.index)
    opened = [s for s in state.open_symbols if s in prices.columns]
    prices = prices[opened].dropna(axis="columns", how="all")

    today = state.history.iloc[-1]
    total, cash = float(today["value"]), float(today["cash"])
    positions = _open_positions(state, total)
    sectors, rows = _allocation(positions, cash, total)
    aligned = state.benchmark.reindex(state.index.index.union(state.benchmark.index)).ffill()
    aligned = aligned.reindex(state.index.index)
    first = aligned.dropna()
    if len(first):
        aligned = 100.0 * aligned / float(first.iloc[0])
    return PortfolioAnalysisOut(
        benchmark=cd.BENCHMARK,
        as_of=last.date(),
        periods=PortfolioPeriods(portfolio=_periods(state.index), benchmark=_periods(aligned)),
        series=_series(state, aligned),
        sectors=sectors,
        positions=rows,
        risk=_risk(state, positions, prices, market, load_macro(session, RISK_FREE_SHORT)),
        correlations=_correlations(positions, prices),
    )


# --- Dividendos --------------------------------------------------------------------------


def _months(received: Sequence[pf.DividendReceived], today: date) -> list[DividendMonthOut]:
    """Total de cada mes, sin huecos, del primer dividendo a hoy."""
    if not received:
        return []
    totals: dict[str, float] = defaultdict(float)
    for d in received:
        totals[f"{d.date:%Y-%m}"] += float(d.amount)
    months = pd.period_range(min(totals), max(max(totals), f"{today:%Y-%m}"), freq="M")
    return [DividendMonthOut(month=str(m), amount=totals.get(str(m), 0.0)) for m in months]


def _upcoming(session: SessionDep, state: svc.State, today: date) -> list[UpcomingDividendOut]:
    rows = session.execute(
        select(CalendarEvent, Instrument)
        .join(Instrument, Instrument.id == CalendarEvent.instrument_id)
        .where(
            Instrument.symbol.in_(state.open_symbols),
            CalendarEvent.type == "ex_dividend",
            CalendarEvent.date >= today,
        )
        .order_by(CalendarEvent.date, Instrument.symbol)
    )
    out = []
    for event, inst in rows:
        per_share = (event.details or {}).get("amount")
        quantity = float(state.ledger.positions[inst.symbol].quantity)
        out.append(
            UpcomingDividendOut(
                ticker=inst.symbol,
                name=inst.name,
                date=event.date,
                per_share=per_share,
                estimated=per_share * quantity if per_share is not None else None,
            )
        )
    return out


@router.get(
    "/dividends",
    response_model=PortfolioDividendsOut | None,
    summary="Dividendos recibidos, proyectados y próximos",
)
def dividends(session: SessionDep, now: NowDep) -> PortfolioDividendsOut | None:
    state = svc.load_state(session)
    if state.history.empty:
        return None
    today = now.date()
    received = state.ledger.dividends
    year_ago = (pd.Timestamp(today) - pd.DateOffset(years=1)).date()
    recent: dict[str, float] = defaultdict(float)
    for d in received:
        if d.date > year_ago:
            recent[d.symbol] += float(d.amount)

    positions = _open_positions(state, float(state.history["value"].iloc[-1]))
    tickers = []
    for p in positions:
        paid = state.dividends.get(p.ticker, [])
        per_share = pd.Series(
            [float(v) for _, v in paid], index=pd.to_datetime([d for d, _ in paid]), dtype="float64"
        )
        # Hasta el último cierre del ticker, como en la ficha: con datos atrasados, contar desde
        # hoy perdería un pago de hace un año sin tener todavía el nuevo.
        dps = dps_ttm(per_share, pd.Timestamp(p.price_date or today)) if paid else 0.0
        if dps == 0 and p.dividends == 0:
            continue
        projected = dps * p.quantity
        tickers.append(
            DividendTickerOut(
                ticker=p.ticker,
                name=p.name,
                quantity=p.quantity,
                dps_ttm=dps,
                projected=projected,
                yield_current=_ratio(projected, p.value),
                yield_on_cost=_ratio(projected, p.cost),
                last_12m=recent.get(p.ticker, 0.0),
                received=p.dividends,
            )
        )
    tickers.sort(key=lambda t: -t.projected)
    projected_total = sum(t.projected for t in tickers)
    return PortfolioDividendsOut(
        as_of=today,
        received=float(sum((d.amount for d in received), pf.ZERO)),
        last_12m=sum(recent.values()),
        projected_12m=projected_total,
        yield_current=_ratio(projected_total, sum(p.value for p in positions)),
        yield_on_cost=_ratio(projected_total, sum(p.cost for p in positions)),
        months=_months(received, today),
        tickers=tickers,
        upcoming=_upcoming(session, state, today),
        rows=[
            DividendRowOut(
                ticker=d.symbol,
                name=state.instruments[d.symbol].name,
                date=d.date,
                shares=float(d.shares) if d.shares is not None else None,
                per_share=float(d.per_share) if d.per_share is not None else None,
                calculated=float(d.calculated) if d.calculated is not None else None,
                amount=float(d.amount),
                transaction_id=d.transaction_id,
            )
            for d in reversed(received)
        ],
    )
