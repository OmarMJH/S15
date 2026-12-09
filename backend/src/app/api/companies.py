"""Ficha de empresa: resumen, precios con indicadores, financieros, ratios y riesgo (PLAN.md 1.18).

Cada pestaña pide sus datos por separado (PLAN.md 2.6) y solo refresca los datasets que usa.
"""

import math
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Annotated, Any, cast

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.orm import Session

from app.analytics import risk, technical
from app.analytics.ratios import Metric, valuation_metrics
from app.analytics.scores import BENEISH_THRESHOLD, BENEISH_WEIGHTS
from app.analytics.scores import MODELS as SCORE_MODELS
from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.labels import RATIO_GROUPS, STATEMENT_LABELS, STATEMENTS, VALUATION_KEYS, Format
from app.api.schemas import (
    AltmanComponentOut,
    AltmanOut,
    Bar,
    BeneishIndexOut,
    BeneishOut,
    CompanySummary,
    CriterionOut,
    CumulativeOut,
    DrawdownOut,
    FibLevelOut,
    FibonacciOut,
    FinancialsOut,
    HistogramBin,
    HistoryPoint,
    Interval,
    LevelOut,
    MetricOut,
    MonthlyRow,
    PeriodKind,
    PeriodOut,
    PeriodReturns,
    PiotroskiOut,
    PriceInfo,
    PriceRange,
    PriceSeriesOut,
    Range52wOut,
    RatioGroupOut,
    RatioOut,
    RatiosOut,
    RiskOut,
    RollingOut,
    ScorePoint,
    ScoresOut,
    SeriesOut,
    SignalOut,
    SignalSummary,
    SourceInfo,
    Statement,
    StatementRow,
    Zone,
)
from app.db.models import CompanyProfile, Instrument, Score
from app.normalization.sectors import industry_label, sector_for
from app.services import company_data as cd
from app.services import freshness, intraday, quotes
from app.services.macro import RISK_FREE_SHORT
from app.services.peers import ensure_profile
from app.services.ratios import current_ratios, dps_ttm, valuation_history
from app.services.readers import (
    FinancialTable,
    load_dividends,
    load_financials,
    load_macro,
    load_metrics,
    load_prices,
)
from app.services.scores import (
    ALTMAN,
    BENEISH,
    PIOTROSKI,
    current_altman,
    ensure_scores,
    is_financial_company,
    load_scores,
)

router = APIRouter(prefix="/companies/{ticker}", tags=["empresas"])

TickerPath = Annotated[str, "Ticker de la acción (ej. AAPL, BRK.B)"]


# --- Utilidades --------------------------------------------------------------------------


def _clean(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _series_values(series: pd.Series) -> list[float | None]:
    return [_clean(v) for v in series.to_numpy()]


def _metric(m: Metric) -> MetricOut:
    return MetricOut(value=_clean(m.value), na_reason=m.na_reason)


def _resolve(session: Session, providers: Any, ticker: str, now: datetime) -> Instrument:
    try:
        symbol = cd.normalize_symbol(ticker)
    except cd.InvalidSymbol as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return cd.ensure_instrument(session, providers, symbol, now)


def _ensure_prices(session: Session, providers: Any, inst: Instrument, now: datetime) -> list[str]:
    try:
        return cd.ensure_prices(session, providers, inst, now)
    except cd.NoData as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _source(session: Session, inst_id: int | None, dataset: str) -> SourceInfo:
    fresh = freshness.get_freshness(session, inst_id, dataset)
    return SourceInfo(
        dataset=dataset,
        source=fresh.source if fresh else None,
        as_of=fresh.last_success_at if fresh else None,
        detail=fresh.last_error if fresh and fresh.last_error else None,
    )


def _signals(ohlc: pd.DataFrame) -> SignalSummary:
    rows = technical.signal_summary(ohlc)
    return SignalSummary(
        rows=[
            SignalOut(indicator=r.indicator, value=_clean(r.value), signal=r.signal, note=r.note)
            for r in rows
        ],
        counts=technical.signal_counts(rows),
    )


def _benchmark_prices(
    session: Session, providers: Any, symbol: str, now: datetime, warnings: list[str]
) -> pd.DataFrame:
    bench = cd.ensure_instrument(session, providers, symbol, now)
    try:
        warnings.extend(cd.ensure_prices(session, providers, bench, now))
    except cd.NoData as exc:
        warnings.append(str(exc))
    return load_prices(session, bench.id)


# --- Resumen -----------------------------------------------------------------------------


@router.get("/summary", response_model=CompanySummary, summary="Resumen de la empresa (módulo A)")
def summary(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> CompanySummary:
    inst = _resolve(session, providers, ticker, now)
    warnings = _ensure_prices(session, providers, inst, now)
    status = cd.ensure_fundamentals(session, providers, inst, now)
    warnings += status.warnings
    warnings += ensure_profile(session, providers, inst, now)
    prices = load_prices(session, inst.id)
    bench = (
        _benchmark_prices(session, providers, cd.BENCHMARK, now, warnings)
        if inst.symbol != cd.BENCHMARK
        else prices
    )
    profile = session.get(CompanyProfile, inst.id)

    price_info = range_out = None
    kpis: dict[str, MetricOut] = {}
    if not prices.empty:
        last_ts = prices.index[-1]
        last = float(prices["close"].iloc[-1])
        prev = float(prices["close"].iloc[-2]) if len(prices) > 1 else None
        price_info = PriceInfo(
            last=last,
            date=last_ts.date(),
            change=last - prev if prev else None,
            change_pct=last / prev - 1 if prev else None,
            currency=inst.currency,
        )
        r52 = technical.range_52w(
            prices["high"].fillna(prices["close"]),
            prices["low"].fillna(prices["close"]),
            prices["close"],
        )
        range_out = Range52wOut(**r52.__dict__)

        dps = dps_ttm(load_dividends(session, inst.id), last_ts)
        if status.available:
            ttm = load_financials(session, inst.id, "TTM").latest()
            val = valuation_metrics(
                price=last,
                shares=ttm.get("diluted_shares"),
                ttm=ttm,
                balance=ttm,
                dps_ttm=dps,
                financial_company=is_financial_company(profile.sic if profile else None),
            )
            for key in ("market_cap", "enterprise_value", "pe", "ev_ebitda", "dividend_yield"):
                kpis[key] = _metric(val[key])
        else:
            na = Metric.na(status.note or "fundamentales no disponibles")
            for key in ("market_cap", "enterprise_value", "pe", "ev_ebitda"):
                kpis[key] = _metric(na)
            kpis["dividend_yield"] = MetricOut(value=dps / last if last > 0 else None)
        beta = risk.beta(prices["adj_close"], bench["adj_close"]) if not bench.empty else None
        kpis["beta"] = MetricOut(
            value=beta, na_reason=None if beta is not None else "historia insuficiente (< 2 años)"
        )
        avg_volume = prices["volume"].iloc[-63:].mean()
        kpis["avg_volume_3m"] = MetricOut(value=_clean(avg_volume))

    ohlc = technical.adjust_ohlc(prices) if not prices.empty else prices
    return CompanySummary(
        ticker=inst.symbol,
        name=inst.name,
        type="etf" if inst.type == "etf" else "stock",
        exchange=inst.exchange,
        cik=inst.cik,
        sic=profile.sic if profile else None,
        sic_description=profile.sic_description if profile else None,
        industry=industry_label(profile.industry) if profile else None,
        sector=sector_for(profile.industry, profile.sic) if profile else None,
        filer_type=profile.filer_type if profile else None,
        fiscal_year_end=profile.fiscal_year_end if profile else None,
        website=profile.website if profile else None,
        price=price_info,
        range_52w=range_out,
        kpis=kpis,
        signals=_signals(ohlc)
        if not prices.empty
        else SignalSummary(rows=[], counts={"alcista": 0, "bajista": 0, "neutral": 0}),
        fundamentals_available=status.available,
        fundamentals_note=status.note,
        sources=[_source(session, inst.id, "prices"), _source(session, inst.id, "fundamentals")],
        warnings=warnings,
    )


# --- Precios e indicadores ---------------------------------------------------------------

INDICATORS: dict[str, Callable[[pd.DataFrame], dict[str, pd.Series]]] = {
    "sma_20": lambda d: {"sma_20": technical.sma(d["close"], 20)},
    "sma_50": lambda d: {"sma_50": technical.sma(d["close"], 50)},
    "sma_200": lambda d: {"sma_200": technical.sma(d["close"], 200)},
    "ema_12": lambda d: {"ema_12": technical.ema(d["close"], 12)},
    "ema_26": lambda d: {"ema_26": technical.ema(d["close"], 26)},
    "bollinger": lambda d: (
        lambda b: {"bb_upper": b.upper, "bb_middle": b.middle, "bb_lower": b.lower}
    )(technical.bollinger(d["close"])),
    "macd": lambda d: (
        lambda m: {"macd": m.macd, "macd_signal": m.signal, "macd_hist": m.histogram}
    )(technical.macd(d["close"])),
    "rsi_14": lambda d: {"rsi_14": technical.rsi(d["close"])},
    "stochastic": lambda d: (lambda s: {"stoch_k": s.k, "stoch_d": s.d})(
        technical.stochastic(d["high"], d["low"], d["close"])
    ),
    "adx": lambda d: (lambda a: {"adx": a.adx, "plus_di": a.plus_di, "minus_di": a.minus_di})(
        technical.adx(d["high"], d["low"], d["close"])
    ),
    "atr_14": lambda d: {"atr_14": technical.atr(d["high"], d["low"], d["close"])},
    "obv": lambda d: {"obv": technical.obv(d["close"], d["volume"])},
    "rvol_20": lambda d: {"rvol_20": technical.relative_volume(d["volume"])},
}
DEFAULT_INDICATORS = ["sma_50", "sma_200", "rsi_14", "macd"]
# Niveles horizontales (no son series): soportes y resistencias, y retrocesos de Fibonacci.
LEVEL_INDICATORS = ("sr", "fibonacci")
RANGE_OFFSETS: dict[str, pd.DateOffset | None] = {
    "1M": pd.DateOffset(months=1),
    "6M": pd.DateOffset(months=6),
    "1A": pd.DateOffset(years=1),
    "5A": pd.DateOffset(years=5),
    "MAX": None,
}


def _aggregate(ohlc: pd.DataFrame, interval: str) -> pd.DataFrame:
    if interval == "D":
        return ohlc
    index = pd.DatetimeIndex(ohlc.index)
    groups = index.to_period("W-FRI" if interval == "W" else "M")
    agg = ohlc.groupby(groups).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    # Etiqueta con el último día hábil real del periodo, no con el fin de semana/mes.
    last_days = index.to_series(index=index).groupby(groups).max()
    agg.index = pd.DatetimeIndex(last_days.loc[agg.index].to_numpy())
    return agg.dropna(subset=["close"])


def _range_start(index: pd.DatetimeIndex, price_range: str) -> pd.Timestamp | None:
    if index.empty:
        return None
    last = index[-1]
    if price_range == "YTD":
        return pd.Timestamp(year=last.year, month=1, day=1)
    offset = RANGE_OFFSETS[price_range]
    return None if offset is None else last - offset


@router.get(
    "/prices", response_model=PriceSeriesOut, summary="Precios e indicadores técnicos (módulo B)"
)
def prices(
    ticker: TickerPath,
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
    range: Annotated[PriceRange, Query(description="Rango visible")] = "1A",
    interval: Annotated[Interval, Query(description="D diario, W semanal, M mensual")] = "D",
    indicators: Annotated[
        list[str] | None,
        Query(description=f"Opciones: {', '.join([*INDICATORS, *LEVEL_INDICATORS])}"),
    ] = None,
    adjusted: Annotated[bool, Query(description="Ajustar OHLC por dividendos")] = True,
) -> PriceSeriesOut:
    # `indicators=` (vacío) pide cero indicadores; sin el parámetro se usan los de por defecto.
    requested = [i for i in indicators if i] if indicators is not None else DEFAULT_INDICATORS
    unknown = [i for i in requested if i not in INDICATORS and i not in LEVEL_INDICATORS]
    if unknown:
        raise HTTPException(
            status_code=422, detail=f"Indicadores desconocidos: {', '.join(unknown)}"
        )
    inst = _resolve(session, providers, ticker, now)
    warnings = _ensure_prices(session, providers, inst, now)
    raw = load_prices(session, inst.id)
    sources = [_source(session, inst.id, "prices")]
    intraday_range = range in intraday.RANGE_SESSIONS
    if intraday_range:
        # Barras de 15 min sin ajustar; los indicadores se calculan sobre ellas.
        warnings = [*warnings, *quotes.ensure_intraday(session, providers, inst, now)]
        data, start = intraday.load_bars(session, inst.id, range)
        # El volumen de 15 min de Yahoo no cuadra con el del día (las barras suman de 0.4 a 2.8
        # veces el diario y traen picos de casi todo el día en 15 min): no se muestra ni entra
        # al OBV.
        data = data.assign(volume=np.nan)
        adjusted = False
        sources.append(_source(session, inst.id, quotes.DATASET))
    else:
        ohlc = (
            technical.adjust_ohlc(raw)
            if adjusted
            else raw[["open", "high", "low", "close", "volume"]]
        )
        data = _aggregate(ohlc, interval)
        start = _range_start(pd.DatetimeIndex(data.index), range)

    computed: dict[str, pd.Series] = {}
    for name in requested:
        if name in INDICATORS and not data.empty:  # 1D/1S sin barras todavía
            computed.update(INDICATORS[name](data))
    visible = data if start is None else data.loc[start:]
    bars = [
        Bar(
            date=ts.date(),
            time=ts.tz_convert("UTC").to_pydatetime() if intraday_range else None,
            open=_clean(o),
            high=_clean(h),
            low=_clean(lo),
            close=float(c),
            volume=_clean(v),
        )
        for ts, o, h, lo, c, v in zip(
            pd.DatetimeIndex(visible.index),
            *(visible[col].to_numpy() for col in ("open", "high", "low", "close", "volume")),
            strict=True,
        )
    ]
    levels = (
        technical.support_resistance(visible["high"], visible["low"], visible["close"])
        if "sr" in requested and not visible.empty
        else []
    )
    fib = (
        technical.fibonacci(visible["high"], visible["low"])
        if "fibonacci" in requested and not visible.empty
        else None
    )
    return PriceSeriesOut(
        ticker=inst.symbol,
        range=range,
        interval=interval,
        adjusted=adjusted,
        bar_minutes=intraday.BAR_MINUTES if intraday_range else None,
        bars=bars,
        indicators={k: _series_values(v.loc[visible.index]) for k, v in computed.items()},
        levels=[
            LevelOut(price=lv.price, kind=lv.kind, touches=lv.touches, last_touch=lv.last_touch)
            for lv in levels
        ],
        fibonacci=FibonacciOut(
            high=fib.high,
            high_date=fib.high_date,
            low=fib.low,
            low_date=fib.low_date,
            trend=fib.trend,
            levels=[FibLevelOut(ratio=r, price=p) for r, p in fib.levels],
        )
        if fib
        else None,
        signals=_signals(technical.adjust_ohlc(raw))
        if not raw.empty
        else SignalSummary(rows=[], counts={"alcista": 0, "bajista": 0, "neutral": 0}),
        sources=sources,
        warnings=warnings,
    )


# --- Estados financieros -----------------------------------------------------------------

PERIOD_TYPES = {"annual": "FY", "quarterly": "Q", "ttm": "TTM"}
DEFAULT_LIMITS = {"annual": 10, "quarterly": 20, "ttm": 12}


def _period_label(kind: str, fy: int, fq: int | None) -> str:
    if kind == "annual" or fq is None:
        return f"FY{fy}"
    prefix = "TTM " if kind == "ttm" else ""
    return f"{prefix}Q{fq} FY{fy}"


@router.get("/financials", response_model=FinancialsOut, summary="Estados financieros (módulo C)")
def financials(
    ticker: TickerPath,
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
    period: Annotated[PeriodKind, Query()] = "annual",
    limit: Annotated[int | None, Query(ge=1, le=40, description="Número de periodos")] = None,
) -> FinancialsOut:
    inst = _resolve(session, providers, ticker, now)
    status = cd.ensure_fundamentals(session, providers, inst, now)
    sources = [_source(session, inst.id, "fundamentals")]
    if not status.available:
        return FinancialsOut(
            ticker=inst.symbol,
            period=period,
            available=False,
            note=status.note,
            periods=[],
            statements=[],
            sources=sources,
            warnings=status.warnings,
        )
    table = load_financials(session, inst.id, PERIOD_TYPES[period])
    periods = table.periods[-(limit or DEFAULT_LIMITS[period]) :]
    statements: list[Statement] = []
    for key, items in STATEMENTS.items():
        rows = []
        for concept, label, fmt in items:
            values = [table.at(p.period_end).get(concept) for p in periods]
            if all(v is None for v in values):
                continue
            rows.append(
                StatementRow(
                    concept=concept,
                    label=label,
                    format=fmt,
                    values=[_clean(v) for v in values],
                    derived=[concept in table.derived.get(p.period_end, set()) for p in periods],
                )
            )
        statements.append(Statement(key=key, label=STATEMENT_LABELS[key], rows=rows))
    return FinancialsOut(
        ticker=inst.symbol,
        period=period,
        available=True,
        note=None,
        periods=[
            PeriodOut(
                label=_period_label(period, p.fiscal_year, p.fiscal_quarter),
                period_end=p.period_end,
                period_start=p.period_start,
                fiscal_year=p.fiscal_year,
                fiscal_quarter=p.fiscal_quarter,
                filed=p.filed,
            )
            for p in periods
        ],
        statements=statements,
        sources=sources,
        warnings=status.warnings,
    )


# --- Ratios ------------------------------------------------------------------------------

HISTORY_YEARS = 10


def _percentile(current: float | None, history: list[float | None]) -> float | None:
    values = [v for v in history if v is not None]
    if current is None or len(values) < 3:
        return None
    tolerance = 1e-9 * max(1.0, abs(current))  # ruido de punto flotante en series constantes
    return 100.0 * sum(v <= current + tolerance for v in values) / len(values)


def _valuation_history(
    ttm: FinancialTable, prices: pd.DataFrame, dividends: pd.Series, financial: bool, since: date
) -> dict[str, list[HistoryPoint]]:
    """Múltiplos al cierre de cada trimestre: precio de ese día ÷ métrica TTM vigente."""
    return {
        key: [HistoryPoint(period_end=d, value=_clean(v)) for d, v in points]
        for key, points in valuation_history(ttm, prices, dividends, financial, since).items()
    }


@router.get("/ratios", response_model=RatiosOut, summary="Ratios fundamentales (módulo D)")
def ratios(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> RatiosOut:
    inst = _resolve(session, providers, ticker, now)
    warnings = _ensure_prices(session, providers, inst, now)
    status = cd.ensure_fundamentals(session, providers, inst, now)
    warnings += status.warnings
    sources = [_source(session, inst.id, "prices"), _source(session, inst.id, "fundamentals")]
    profile = session.get(CompanyProfile, inst.id)
    financial = is_financial_company(profile.sic if profile else None)
    if not status.available:
        return RatiosOut(
            ticker=inst.symbol,
            available=False,
            note=status.note,
            period_end=None,
            price_date=None,
            financial_company=financial,
            groups=[],
            sources=sources,
            warnings=warnings,
        )

    prices = load_prices(session, inst.id)
    dividends = load_dividends(session, inst.id)
    ttm = load_financials(session, inst.id, "TTM")
    metrics_ttm = load_metrics(session, inst.id, "TTM")
    metrics_fy = load_metrics(session, inst.id, "FY")
    last_ts = prices.index[-1]
    last_price = float(prices["close"].iloc[-1])
    latest_ttm = ttm.periods[-1].period_end if ttm.periods else None
    since = (latest_ttm or last_ts.date()) - timedelta(days=round(365.25 * HISTORY_YEARS))

    current = current_ratios(
        price=last_price,
        dps=dps_ttm(dividends, last_ts),
        ttm=ttm,
        metrics_ttm=metrics_ttm,
        metrics_fy=metrics_fy,
        financial=financial,
    )
    val_history = _valuation_history(ttm, prices, dividends, financial, since)
    fy_points = [d for d in sorted(metrics_fy) if d >= since]

    groups: list[RatioGroupOut] = []
    for group_key, group_label, items in RATIO_GROUPS:
        metrics: list[RatioOut] = []
        for key, label, fmt in items:
            value, reason = _clean(current[key].value), current[key].na_reason
            if key in VALUATION_KEYS:
                history = val_history.get(key, []) if key != "peg" else []
            else:
                history = [
                    HistoryPoint(
                        period_end=d,
                        value=_clean(metrics_fy[d][key].value) if key in metrics_fy[d] else None,
                    )
                    for d in fy_points
                ]
            metrics.append(
                RatioOut(
                    key=key,
                    label=label,
                    format=fmt,
                    value=value,
                    na_reason=None if value is not None else reason,
                    percentile=_percentile(value, [h.value for h in history]),
                    history=history,
                )
            )
        groups.append(RatioGroupOut(key=group_key, label=group_label, metrics=metrics))

    return RatiosOut(
        ticker=inst.symbol,
        available=True,
        note=None,
        period_end=latest_ttm,
        price_date=last_ts.date(),
        financial_company=financial,
        groups=groups,
        sources=sources,
        warnings=warnings,
    )


# --- Riesgo ------------------------------------------------------------------------------

HISTOGRAM_WIDTH = 0.005  # 0.5 %


def _histogram(returns: pd.Series) -> list[HistogramBin]:
    if returns.empty:
        return []
    lo = math.floor(float(returns.min()) / HISTOGRAM_WIDTH) * HISTOGRAM_WIDTH
    hi = math.ceil(float(returns.max()) / HISTOGRAM_WIDTH) * HISTOGRAM_WIDTH
    edges = np.arange(lo, hi + HISTOGRAM_WIDTH / 2, HISTOGRAM_WIDTH)
    if len(edges) < 2:
        edges = np.array([lo, lo + HISTOGRAM_WIDTH])
    counts, edges = np.histogram(returns.to_numpy(), bins=edges)
    return [
        HistogramBin(start=round(float(a), 6), end=round(float(b), 6), count=int(c))
        for a, b, c in zip(edges[:-1], edges[1:], counts, strict=True)
    ]


@router.get("/risk", response_model=RiskOut, summary="Riesgo y rendimiento (módulo E)")
def risk_view(
    ticker: TickerPath,
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
    benchmark: Annotated[str, Query(description="ETF de comparación")] = cd.BENCHMARK,
    years: Annotated[int, Query(ge=1, le=30, description="Ventana de las gráficas")] = 5,
) -> RiskOut:
    inst = _resolve(session, providers, ticker, now)
    warnings = _ensure_prices(session, providers, inst, now)
    bench_symbol = cd.normalize_symbol(benchmark)
    bench = _benchmark_prices(session, providers, bench_symbol, now, warnings)
    warnings += cd.ensure_risk_free(session, providers, now)

    prices = load_prices(session, inst.id)
    adj, close = prices["adj_close"], prices["close"]
    rets = risk.daily_returns(adj)
    b_adj = bench["adj_close"] if not bench.empty else pd.Series(dtype="float64")
    b_rets = risk.daily_returns(b_adj)

    rate = load_macro(session, RISK_FREE_SHORT)
    rf_note = None
    if rate.empty:
        rf_note = "Sin tasa libre de riesgo: Sharpe, Sortino y alfa usan R_f = 0"
        rf_daily: pd.Series | float = 0.0
        rf_annual = 0.0
    else:
        rf_daily = risk.daily_risk_free(rate, pd.DatetimeIndex(rets.index))
        rf_annual = float(rate.iloc[-1]) / 100.0

    one_year = rets.iloc[-risk.TRADING_DAYS :]
    rf_1y = rf_daily.loc[one_year.index] if isinstance(rf_daily, pd.Series) else rf_daily
    asset_beta = risk.beta(adj, b_adj) if not b_adj.empty else None
    if asset_beta is None and not b_adj.empty:
        asset_beta = risk.beta(adj, b_adj, years=1, freq="D", min_observations=120)
    bench_1y = b_rets.iloc[-risk.TRADING_DAYS :]
    kpis = {
        "volatility": MetricOut(value=risk.annualized_volatility(one_year)),
        "beta": MetricOut(
            value=asset_beta, na_reason=None if asset_beta is not None else "historia insuficiente"
        ),
        "sharpe": MetricOut(value=risk.sharpe(one_year, rf_1y)),
        "sortino": MetricOut(value=risk.sortino(one_year, rf_1y)),
        "alpha": MetricOut(
            value=risk.jensen_alpha(
                risk.annualized_return(one_year),
                risk.annualized_return(bench_1y),
                rf_annual,
                asset_beta,
            )
        ),
        "var_95": MetricOut(value=risk.value_at_risk(one_year)),
        "cvar_95": MetricOut(value=risk.conditional_value_at_risk(one_year)),
        "correlation": MetricOut(value=risk.correlation(one_year, bench_1y)),
        **{
            f"cagr_{n}y": MetricOut(
                value=risk.price_cagr(adj, n),
                na_reason=None if risk.price_cagr(adj, n) is not None else "historia insuficiente",
            )
            for n in (1, 3, 5, 10)
        },
    }
    for m in kpis.values():
        if m.value is None and m.na_reason is None:
            m.na_reason = "historia insuficiente"

    start = adj.index[-1] - pd.DateOffset(years=years)
    window = adj.loc[start:]
    dd = risk.max_drawdown(window)
    joined = pd.concat([window, b_adj.loc[start:]], axis=1, join="outer").ffill()
    joined.columns = ["ticker", "benchmark"]
    joined = joined.loc[window.index]
    base = joined.bfill().iloc[0]
    cumulative = 100.0 * joined / base
    dd_series = risk.drawdown_series(window)
    w_rets = rets.loc[start:]
    rolling = pd.DataFrame(
        {
            "volatility_63": risk.rolling_volatility(rets, 63),
            "volatility_252": risk.rolling_volatility(rets, 252),
            "beta_252": risk.rolling_beta(rets, b_rets, 252) if not b_rets.empty else np.nan,
            "sharpe_252": risk.rolling_sharpe(rets, 252, rf_daily),
        }
    ).loc[w_rets.index]
    monthly = risk.monthly_returns(window)

    return RiskOut(
        ticker=inst.symbol,
        benchmark=bench_symbol,
        as_of=adj.index[-1].date(),
        window_years=years,
        kpis=kpis,
        max_drawdown=DrawdownOut(**dd.__dict__) if dd else None,
        period_returns=PeriodReturns(
            price=risk.period_returns(close),
            total=risk.period_returns(adj),
            benchmark=risk.period_returns(b_adj),
        ),
        cumulative=CumulativeOut(
            dates=[d.date() for d in cumulative.index],
            ticker=_series_values(cumulative["ticker"]),
            benchmark=_series_values(cumulative["benchmark"]),
        ),
        drawdown=SeriesOut(
            dates=[d.date() for d in dd_series.index], values=_series_values(dd_series)
        ),
        histogram=_histogram(one_year),
        var_95=risk.value_at_risk(one_year),
        rolling=RollingOut(
            dates=[d.date() for d in rolling.index],
            **{col: _series_values(rolling[col]) for col in rolling.columns},
        ),
        monthly=[
            MonthlyRow(year=int(cast(int, year)), months=[_clean(row.get(m)) for m in range(1, 13)])
            for year, row in monthly.iterrows()
        ],
        risk_free_note=rf_note,
        sources=[
            _source(session, inst.id, "prices"),
            _source(session, None, f"macro:{RISK_FREE_SHORT}"),
        ],
        warnings=warnings,
    )


# --- Scores de calidad -------------------------------------------------------------------

CRITERION_FORMATS: dict[str, Format] = {
    "roa_positive": "percent",
    "cfo_positive": "currency",
    "roa_improved": "percent",
    "accruals": "currency",
    "leverage_down": "percent",
    "current_ratio_up": "ratio",
    "no_dilution": "shares",
    "gross_margin_up": "percent",
    "asset_turnover_up": "ratio",
}
MODEL_LABELS = {"Z": "Z original (manufactura)", "Z''": "Z″ (no manufactura)"}
COMPONENT_LABELS = {
    "x1": "Capital de trabajo / activo total",
    "x2": "Utilidades retenidas / activo total",
    "x3": "EBIT / activo total",
    "x4": "Capital a valor de mercado / pasivo total",
    "x5": "Ventas / activo total",
}


# (etiqueta, promedio de las no manipuladoras, promedio de las manipuladoras) en Beneish (1999).
BENEISH_INDICES = {
    "dsri": ("Días de cobranza (DSRI)", 1.031, 1.465),
    "gmi": ("Margen bruto (GMI)", 1.014, 1.193),
    "aqi": ("Calidad de los activos (AQI)", 1.039, 1.254),
    "sgi": ("Crecimiento de ventas (SGI)", 1.134, 1.607),
    "depi": ("Depreciación (DEPI)", 1.001, 1.077),
    "sgai": ("Gasto de venta y administración (SGAI)", 1.054, 1.041),
    "lvgi": ("Apalancamiento (LVGI)", 1.037, 1.111),
    "tata": ("Devengos / activo total (TATA)", 0.018, 0.031),
}


def _zone(value: Any) -> Zone | None:
    return value if value in ("segura", "gris", "peligro") else None


def _piotroski_out(rows: list[Score]) -> PiotroskiOut | None:
    if not rows:
        return None
    last = rows[-1]
    details = last.details
    return PiotroskiOut(
        fiscal_year=last.fiscal_year,
        period_end=last.period_end,
        score=None if last.value is None else int(last.value),
        evaluated=int(details.get("evaluated", 0)),
        na_reason=details.get("na_reason"),
        criteria=[
            CriterionOut(
                key=c["key"],
                label=c["label"],
                group=c["group"],
                passed=c["passed"],
                current=_clean(c["current"]),
                previous=_clean(c["previous"]),
                format=CRITERION_FORMATS.get(c["key"], "ratio"),
                note=c.get("note"),
            )
            for c in details.get("criteria", [])
        ],
        history=[
            ScorePoint(fiscal_year=r.fiscal_year, period_end=r.period_end, value=r.value)
            for r in rows
        ],
    )


def _beneish_out(rows: list[Score]) -> BeneishOut | None:
    if not rows:
        return None
    last = rows[-1]
    details = last.details
    indices = {i["key"]: i for i in details.get("indices", [])}
    out = []
    for key, weight in BENEISH_WEIGHTS.items():
        label, typical, manipulators = BENEISH_INDICES[key]
        item = indices.get(key, {})
        value = _clean(item.get("value"))
        out.append(
            BeneishIndexOut(
                key=key,
                label=label,
                weight=weight,
                value=value,
                contribution=None if value is None else weight * value,
                neutral=bool(item.get("neutral", False)),
                note=item.get("note"),
                typical=typical,
                manipulators=manipulators,
            )
        )
    return BeneishOut(
        fiscal_year=last.fiscal_year,
        period_end=last.period_end,
        value=_clean(last.value),
        flagged=details.get("flagged"),
        threshold=BENEISH_THRESHOLD,
        na_reason=details.get("na_reason"),
        indices=out,
        history=[
            ScorePoint(fiscal_year=r.fiscal_year, period_end=r.period_end, value=_clean(r.value))
            for r in rows
        ],
    )


@router.get("/scores", response_model=ScoresOut, summary="Scores de calidad (módulo F)")
def scores(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> ScoresOut:
    inst = _resolve(session, providers, ticker, now)
    warnings = _ensure_prices(session, providers, inst, now)
    status = cd.ensure_fundamentals(session, providers, inst, now)
    warnings += status.warnings
    sources = [_source(session, inst.id, "prices"), _source(session, inst.id, "fundamentals")]
    profile = session.get(CompanyProfile, inst.id)
    sic = profile.sic if profile else None
    financial = is_financial_company(sic)
    if not status.available:
        return ScoresOut(
            ticker=inst.symbol,
            available=False,
            note=status.note,
            financial_company=financial,
            piotroski=None,
            altman=None,
            beneish=None,
            sources=sources,
            warnings=warnings,
        )

    ensure_scores(session, inst.id, sic)
    stored = load_scores(session, inst.id)
    prices = load_prices(session, inst.id)
    ttm = load_financials(session, inst.id, "TTM")
    price = float(prices["close"].iloc[-1]) if not prices.empty else None
    z = current_altman(ttm.latest(), price=price, sic=sic, financial_company=financial)
    weights, safe, distress = SCORE_MODELS[z.model]
    labels = {**COMPONENT_LABELS}
    if z.model == "Z''":
        labels["x4"] = "Capital contable / pasivo total"
    altman = AltmanOut(
        model=z.model,
        label=MODEL_LABELS[z.model],
        value=_clean(z.value),
        zone=z.zone,
        na_reason=z.na_reason,
        period_end=ttm.periods[-1].period_end if ttm.periods else None,
        price_date=prices.index[-1].date() if not prices.empty else None,
        safe_above=safe,
        distress_below=distress,
        components=[
            AltmanComponentOut(key=k, label=labels[k], weight=w, value=_clean(z.components.get(k)))
            for k, w in weights.items()
        ],
        history=[
            ScorePoint(
                fiscal_year=r.fiscal_year,
                period_end=r.period_end,
                value=_clean(r.value),
                zone=_zone(r.details.get("zone")),
            )
            for r in stored.get(ALTMAN, [])
        ],
    )
    return ScoresOut(
        ticker=inst.symbol,
        available=True,
        note=None,
        financial_company=financial,
        piotroski=_piotroski_out(stored.get(PIOTROSKI, [])),
        altman=altman,
        beneish=_beneish_out(stored.get(BENEISH, [])),
        sources=sources,
        warnings=warnings,
    )
