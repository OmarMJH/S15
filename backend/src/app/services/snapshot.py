"""Snapshot diario de la lista de interés (PLAN.md 2.5).

Cada día se guarda una "foto" con el último valor de cada métrica y señal de cada ticker de la
lista. Alimenta la lista, el screener y el dashboard. Se arma solo con datos ya guardados (no
llama a proveedores), así que se puede recalcular cuantas veces haga falta: después del job de
precios, después del de filings, al agregar un ticker y al pulsar "Actualizar ahora".

Con el mercado abierto, el job de cotizaciones arma la misma foto con la cotización como barra
provisional del día (`LiveQuote`) y la guarda aparte, en `intraday_quotes` (ver
`services.quotes`): `metrics_snapshot` solo tiene fotos de cierre.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.analytics import risk, technical
from app.analytics.news import MIN_NEWS, market_day, tally
from app.analytics.ratios import Metric, return_on_capital, stability
from app.db.models import CompanyProfile, Instrument, MetricsSnapshot
from app.db.upsert import upsert
from app.normalization.sectors import industry_label, sector_for
from app.services import company_data as cd
from app.services import freshness, sentiment
from app.services.fundamentals import FOREIGN_FILERS, renormalize_if_stale
from app.services.macro import RISK_FREE_SHORT
from app.services.ratios import RATIO_KEYS, current_ratios, dps_ttm
from app.services.readers import (
    FinancialTable,
    StoredMetric,
    load_dividends,
    load_financials,
    load_macro,
    load_metrics,
    load_prices,
)
from app.services.scores import (
    BENEISH,
    PIOTROSKI,
    current_altman,
    ensure_scores,
    is_financial_company,
    load_scores,
)

# Sube cuando cambia el contenido: la API recalcula al vuelo las fotos de una versión anterior.
SNAPSHOT_VERSION = 5
# Sesiones desde el cruce de la SMA 50 sobre la SMA 200 para considerarlo reciente.
RECENT_CROSS_SESSIONS = 20
RETURN_PERIODS = {
    "return_1m": "1M",
    "return_3m": "3M",
    "return_6m": "6M",
    "return_ytd": "YTD",
    "return_1y": "1A",
    "return_3y": "3A",
    "return_5y": "5A",
}
NA_ETF = "Los ETF no tienen estados financieros"
# Métricas fundamentales del snapshot que no están en la pestaña Ratios.
EXTRA_KEYS = (
    "piotroski",
    "altman_z",
    "beneish_m",
    "return_on_capital",
    "operating_margin_stability",
)
# Años fiscales (de los últimos 5) necesarios para medir la estabilidad del margen.
STABILITY_MIN_YEARS = 4
# Sentimiento de noticias (3.4): días de la ventana, que termina en la fecha de la foto.
NEWS_DAYS = 7
NEWS_KEYS = ("news_sentiment_7d", "news_count_7d")


@dataclass(frozen=True)
class SnapshotContext:
    """Datos comunes a todos los tickers de un lote: benchmark, tasa libre de riesgo y el día
    (en Nueva York) en que termina la ventana de noticias."""

    bench_adj: pd.Series
    risk_free: pd.Series  # % anual (DTB3); vacía si no hay
    today: date | None = None  # None: el día en que se calcula


def load_context(session: Session, now: datetime | None = None) -> SnapshotContext:
    bench = cd.get_instrument(session, cd.BENCHMARK)
    prices = load_prices(session, bench.id) if bench is not None else pd.DataFrame()
    return SnapshotContext(
        bench_adj=prices["adj_close"] if not prices.empty else pd.Series(dtype="float64"),
        risk_free=load_macro(session, RISK_FREE_SHORT),
        today=market_day(now or datetime.now(UTC)),
    )


def _num(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def golden_cross_sessions(sma_fast: pd.Series, sma_slow: pd.Series) -> int | None:
    """Sesiones desde que la SMA rápida cruzó por encima de la lenta.

    `None` si hoy está por debajo o si el cruce es anterior a la historia disponible.
    """
    diff = (sma_fast - sma_slow).dropna()
    if diff.empty or diff.iloc[-1] <= 0:
        return None
    below = (diff <= 0).to_numpy().nonzero()[0]
    if len(below) == 0:
        return None
    first_above = int(below[-1]) + 1
    return len(diff) - 1 - first_above


# Grupos de campos que dependen solo del precio; el backtesting calcula solo los que usa.
PriceGroup = str
RETURNS, TECHNICAL, RISK = "returns", "technical", "risk"
PRICE_GROUPS: tuple[PriceGroup, ...] = (RETURNS, TECHNICAL, RISK)
TECHNICAL_KEYS = (
    "rsi_14",
    "pct_from_high",
    "golden_cross_days",
    "signals_bullish",
    "signals_bearish",
)
RISK_KEYS = ("volatility", "beta", "sharpe", "max_drawdown_1y")
FLAG_KEYS = ("above_sma200", "golden_cross", "macd_bullish")


def _technical(prices: pd.DataFrame) -> tuple[dict[str, float | None], dict[str, bool | None]]:
    ohlc = technical.adjust_ohlc(prices)
    close = ohlc["close"]
    sma50, sma200 = technical.sma(close, 50), technical.sma(close, 200)
    price = float(close.iloc[-1])
    last_200 = _num(sma200.iloc[-1])
    last_50 = _num(sma50.iloc[-1])
    m = technical.macd(close)
    macd_now, signal_now = _num(m.macd.iloc[-1]), _num(m.signal.iloc[-1])
    rows = technical.signal_summary(ohlc)
    counts = technical.signal_counts(rows)
    r52 = technical.range_52w(
        prices["high"].fillna(prices["close"]),
        prices["low"].fillna(prices["close"]),
        prices["close"],
    )
    values: dict[str, float | None] = {
        "rsi_14": _num(technical.rsi(close).iloc[-1]),
        "pct_from_high": r52.pct_from_high,
        "golden_cross_days": _num(golden_cross_sessions(sma50, sma200)),
        "signals_bullish": float(counts["alcista"]),
        "signals_bearish": float(counts["bajista"]),
    }
    flags: dict[str, bool | None] = {
        "above_sma200": None if last_200 is None else price > last_200,
        "golden_cross": None if last_50 is None or last_200 is None else last_50 > last_200,
        "macd_bullish": None if macd_now is None or signal_now is None else macd_now > signal_now,
    }
    return values, flags


def _risk(prices: pd.DataFrame, ctx: SnapshotContext) -> dict[str, float | None]:
    adj = prices["adj_close"]
    rets = risk.daily_returns(adj)
    one_year = rets.iloc[-risk.TRADING_DAYS :]
    if ctx.risk_free.empty:
        rf: pd.Series | float = 0.0
    else:
        rf = risk.daily_risk_free(ctx.risk_free, pd.DatetimeIndex(one_year.index))
    beta = None
    if not ctx.bench_adj.empty:
        beta = risk.beta(adj, ctx.bench_adj)
        if beta is None:
            beta = risk.beta(adj, ctx.bench_adj, years=1, freq="D", min_observations=120)
    window = adj.loc[adj.index[-1] - pd.DateOffset(years=1) :]
    dd = risk.max_drawdown(window)
    return {
        "volatility": risk.annualized_volatility(one_year),
        "beta": beta,
        "sharpe": risk.sharpe(one_year, rf),
        "max_drawdown_1y": dd.value if dd else None,
    }


def price_values(
    prices: pd.DataFrame,
    ctx: SnapshotContext,
    groups: Iterable[PriceGroup] = PRICE_GROUPS,
) -> tuple[dict[str, float | None], dict[str, bool | None]]:
    """Campos que dependen solo del precio, al último día de `prices`.

    El precio y el cambio del día siempre van; `groups` elige rendimientos, técnico y riesgo.
    """
    wanted = set(groups)
    close = prices["close"]
    values: dict[str, float | None] = {
        "price": float(close.iloc[-1]),
        "change_1d": float(close.iloc[-1] / close.iloc[-2] - 1) if len(close) > 1 else None,
    }
    flags: dict[str, bool | None] = {}
    if RETURNS in wanted:
        total = risk.period_returns(prices["adj_close"])
        values.update({key: total[label] for key, label in RETURN_PERIODS.items()})
    if TECHNICAL in wanted:
        tech_values, flags = _technical(prices)
        values.update(tech_values)
    if RISK in wanted:
        values.update(_risk(prices, ctx))
    return values, flags


@dataclass(frozen=True)
class LiveQuote:
    """Cotización de la sesión en curso; entra a la foto como barra provisional de `day`."""

    day: date
    quote_at: datetime
    price: float
    open: float | None = None
    high: float | None = None
    low: float | None = None
    volume: int | None = None


def with_quote(prices: pd.DataFrame, quote: LiveQuote) -> pd.DataFrame:
    """Precios diarios más la barra provisional del día, si es posterior al último cierre.

    Sin dividendos ni splits posteriores, el cierre ajustado de hoy es el precio mismo.
    """
    day = pd.Timestamp(quote.day)
    if not prices.empty and day <= prices.index[-1]:
        return prices
    price = quote.price
    bar = pd.DataFrame(
        {
            "open": [quote.open or price],
            "high": [max(quote.high or price, price)],
            "low": [min(quote.low or price, price)],
            "close": [price],
            "adj_close": [price],
            "volume": [float(quote.volume) if quote.volume is not None else float("nan")],
        },
        index=pd.DatetimeIndex([day], name="date"),
    )
    return bar if prices.empty else pd.concat([prices, bar])


def _spark(prices: pd.DataFrame) -> list[float]:
    """Cierres semanales del último año (para la miniatura de la tabla)."""
    close = prices["close"]
    year = close.loc[close.index[-1] - pd.DateOffset(years=1) :]
    weekly = year.resample("W-FRI").last().dropna()
    return [round(float(v), 4) for v in weekly.to_numpy()]


def _fundamentals_note(session: Session, inst: Instrument) -> str | None:
    """Motivo por el que no hay fundamentales, o `None` si los hay."""
    if inst.type == "etf":
        return NA_ETF
    profile = session.get(CompanyProfile, inst.id)
    if profile is not None and profile.filer_type in FOREIGN_FILERS:
        return f"No disponibles (reporta {profile.filer_type})"
    return None


@dataclass(frozen=True)
class FundamentalInputs:
    """Lo que el snapshot toma de los fundamentales: el último TTM con sus métricas, las del
    último año fiscal (y el margen operativo de los anteriores), el último F-Score y el último
    M-Score de Beneish.

    Salen de las tablas (`stored_inputs`) o de un estado point-in-time (`services.pit`).
    """

    ttm: FinancialTable
    metrics_ttm: dict[date, dict[str, StoredMetric]]
    metrics_fy: dict[date, dict[str, StoredMetric]]
    piotroski: Metric
    beneish: Metric

    @property
    def period_end(self) -> date:
        return self.ttm.periods[-1].period_end


def stored_inputs(session: Session, inst: Instrument, sic: str | None) -> FundamentalInputs | None:
    """Insumos fundamentales guardados hoy; `None` si no hay TTM."""
    ttm = load_financials(session, inst.id, "TTM")
    if not ttm.periods:
        return None
    ensure_scores(session, inst.id, sic)
    scores = load_scores(session, inst.id)

    def last_score(kind: str) -> Metric:
        rows = scores.get(kind, [])
        if not rows:
            return Metric.na("faltan datos")
        return Metric(rows[-1].value, rows[-1].details.get("na_reason"))

    return FundamentalInputs(
        ttm=ttm,
        metrics_ttm=load_metrics(session, inst.id, "TTM"),
        metrics_fy=load_metrics(session, inst.id, "FY"),
        piotroski=last_score(PIOTROSKI),
        beneish=last_score(BENEISH),
    )


def fundamental_ratios(
    *,
    price: float,
    dps: float,
    inputs: FundamentalInputs | None,
    reason: str,
    sic: str | None,
) -> tuple[dict[str, Metric], str | None]:
    """Ratios, scores y estabilidad del snapshot al precio dado, y la zona de Altman.

    Sin insumos, todo es N/A por `reason` salvo el dividend yield (los ETF también pagan).
    """
    if inputs is None:
        ratios = {key: Metric.na(reason) for key in (*RATIO_KEYS, *EXTRA_KEYS)}
        ratios["dividend_yield"] = Metric(dps / price) if price > 0 else Metric.na("precio ≤ 0")
        return ratios, None
    financial = is_financial_company(sic)
    ttm, metrics_fy = inputs.ttm, inputs.metrics_fy
    ratios = current_ratios(
        price=price,
        dps=dps,
        ttm=ttm,
        metrics_ttm=inputs.metrics_ttm,
        metrics_fy=metrics_fy,
        financial=financial,
    )
    ratios["return_on_capital"] = return_on_capital(ttm.latest(), financial_company=financial)
    margins = [metrics_fy[d].get("operating_margin") for d in sorted(metrics_fy)[-5:]]
    ratios["operating_margin_stability"] = stability(
        [m.value if m else None for m in margins], min_points=STABILITY_MIN_YEARS
    )
    ratios["piotroski"] = inputs.piotroski
    ratios["beneish_m"] = inputs.beneish
    z = current_altman(ttm.latest(), price=price, sic=sic, financial_company=financial)
    ratios["altman_z"] = Metric(z.value, z.na_reason)
    return ratios, z.zone


def news_metrics(session: Session, inst: Instrument, last_day: date) -> dict[str, Metric]:
    """Índice de sentimiento y titulares que mencionan a la empresa en los 7 días que terminan
    en `last_day` (el día del cálculo, como en la ficha: las noticias no esperan al cierre)."""
    if inst.type == "etf":
        return {key: Metric.na("no aplica a ETF") for key in NEWS_KEYS}
    fresh = freshness.get_freshness(session, inst.id, "news")
    if fresh is None or fresh.last_success_at is None:
        return {key: Metric.na("sin noticias descargadas") for key in NEWS_KEYS}
    first = last_day - timedelta(days=NEWS_DAYS - 1)
    since = datetime.combine(first - timedelta(days=1), time(), tzinfo=UTC)
    items = [
        i
        for i in sentiment.load_scored(session, inst, since, sentiment.matcher_for(inst))
        if first <= market_day(i.published_at) <= last_day and i.mentions
    ]
    week = tally(items)
    if week.average is not None:
        average = Metric(week.average)
    elif len(items) >= MIN_NEWS:
        average = Metric.na("titulares sin calificar")
    else:
        average = Metric.na(f"menos de {MIN_NEWS} titulares que la mencionen en 7 días")
    return {"news_sentiment_7d": average, "news_count_7d": Metric(float(len(items)))}


def merge_values(
    values: dict[str, float | None], ratios: dict[str, Metric]
) -> tuple[dict[str, float | None], dict[str, str]]:
    """Une los campos de precio con los ratios y arma el motivo de cada N/A."""
    out = dict(values)
    na: dict[str, str] = {}
    for key, metric in ratios.items():
        out[key] = _num(metric.value)
        if out[key] is None and metric.na_reason:
            na[key] = metric.na_reason
    for key, value in out.items():
        if value is None and key not in na:
            na[key] = "historia insuficiente"
    return {k: _num(v) for k, v in out.items()}, na


def compute_snapshot(
    session: Session, inst: Instrument, ctx: SnapshotContext, quote: LiveQuote | None = None
) -> dict[str, Any] | None:
    """Foto del ticker con los datos guardados; `None` si todavía no tiene precios.

    Con `quote`, la cotización entra como barra provisional del día: precio, cambio,
    rendimientos, técnico, riesgo y los múltiplos de valoración se calculan a ese precio.
    """
    prices = load_prices(session, inst.id)
    if quote is not None:
        prices = with_quote(prices, quote)
    if prices.empty:
        return None
    last_ts = prices.index[-1]
    profile = session.get(CompanyProfile, inst.id)
    sic = profile.sic if profile else None

    values, flags = price_values(prices, ctx)
    price = values["price"]
    assert price is not None
    dps = dps_ttm(load_dividends(session, inst.id), last_ts)
    note = _fundamentals_note(session, inst)
    inputs = None
    if note is None:
        renormalize_if_stale(session, inst)  # solo con respuestas guardadas
        inputs = stored_inputs(session, inst, sic)
    ratios, zone = fundamental_ratios(
        price=price,
        dps=dps,
        inputs=inputs,
        reason=note or "fundamentales no disponibles",
        sic=sic,
    )
    ratios.update(news_metrics(session, inst, ctx.today or market_day(datetime.now(UTC))))
    merged, na = merge_values(values, ratios)

    live = quote is not None and pd.Timestamp(quote.day) == last_ts
    return {
        "version": SNAPSHOT_VERSION,
        "as_of": last_ts.date().isoformat(),
        "quote_at": quote.quote_at.isoformat() if quote is not None and live else None,
        "sector": sector_for(profile.industry, profile.sic) if profile else None,
        "industry": (industry_label(profile.industry) or profile.sic_description)
        if profile
        else None,
        "fundamentals_period_end": inputs.period_end.isoformat() if inputs else None,
        "altman_zone": zone,
        "values": merged,
        "flags": flags,
        "na": na,
        "spark": _spark(prices),
    }


def store_snapshot(session: Session, inst: Instrument, data: dict[str, Any]) -> None:
    upsert(
        session,
        MetricsSnapshot,
        [
            {
                "instrument_id": inst.id,
                "as_of": date.fromisoformat(data["as_of"]),
                "metrics": data,
            }
        ],
    )


def refresh_snapshots(
    session: Session,
    instruments: Iterable[Instrument],
    ctx: SnapshotContext | None = None,
    now: datetime | None = None,
) -> int:
    """Recalcula y guarda la foto de cada instrumento. Devuelve cuántas se guardaron."""
    ctx = ctx or load_context(session, now)
    stored = 0
    for inst in instruments:
        data = compute_snapshot(session, inst, ctx)
        if data is not None:
            store_snapshot(session, inst, data)
            stored += 1
    return stored


def latest_snapshots(session: Session, instrument_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """Última foto guardada de cada instrumento."""
    ids = list(instrument_ids)
    if not ids:
        return {}
    rows = session.execute(
        select(MetricsSnapshot.instrument_id, MetricsSnapshot.metrics)
        .where(MetricsSnapshot.instrument_id.in_(ids))
        .ext(distinct_on(MetricsSnapshot.instrument_id))
        .order_by(MetricsSnapshot.instrument_id, MetricsSnapshot.as_of.desc())
    )
    return {int(iid): dict(metrics) for iid, metrics in rows}
