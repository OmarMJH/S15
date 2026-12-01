"""Snapshot diario de la lista de interés (PLAN.md 2.5).

Cada día se guarda una "foto" con el último valor de cada métrica y señal de cada ticker de la
lista. Alimenta la lista, el screener y el dashboard. Se arma solo con datos ya guardados (no
llama a proveedores), así que se puede recalcular cuantas veces haga falta: después del job de
precios, después del de filings, al agregar un ticker y al pulsar "Actualizar ahora".
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.analytics import risk, technical
from app.analytics.ratios import Metric, return_on_capital, stability
from app.db.models import CompanyProfile, Instrument, MetricsSnapshot
from app.db.upsert import upsert
from app.normalization.sectors import industry_label, sector_for
from app.services import company_data as cd
from app.services.fundamentals import FOREIGN_FILERS, renormalize_if_stale
from app.services.macro import RISK_FREE_SHORT
from app.services.ratios import RATIO_KEYS, current_ratios, dps_ttm
from app.services.readers import (
    load_dividends,
    load_financials,
    load_macro,
    load_metrics,
    load_prices,
)
from app.services.scores import (
    PIOTROSKI,
    current_altman,
    ensure_scores,
    is_financial_company,
    load_scores,
)

# Sube cuando cambia el contenido: la API recalcula al vuelo las fotos de una versión anterior.
SNAPSHOT_VERSION = 4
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
EXTRA_KEYS = ("piotroski", "altman_z", "return_on_capital", "operating_margin_stability")
# Años fiscales (de los últimos 5) necesarios para medir la estabilidad del margen.
STABILITY_MIN_YEARS = 4


@dataclass(frozen=True)
class SnapshotContext:
    """Datos comunes a todos los tickers de un lote: benchmark y tasa libre de riesgo."""

    bench_adj: pd.Series
    risk_free: pd.Series  # % anual (DTB3); vacía si no hay


def load_context(session: Session) -> SnapshotContext:
    bench = cd.get_instrument(session, cd.BENCHMARK)
    prices = load_prices(session, bench.id) if bench is not None else pd.DataFrame()
    return SnapshotContext(
        bench_adj=prices["adj_close"] if not prices.empty else pd.Series(dtype="float64"),
        risk_free=load_macro(session, RISK_FREE_SHORT),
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


def compute_snapshot(
    session: Session, inst: Instrument, ctx: SnapshotContext
) -> dict[str, Any] | None:
    """Foto del ticker con los datos guardados; `None` si todavía no tiene precios."""
    prices = load_prices(session, inst.id)
    if prices.empty:
        return None
    last_ts = prices.index[-1]
    close = prices["close"]
    price = float(close.iloc[-1])
    profile = session.get(CompanyProfile, inst.id)

    values: dict[str, float | None] = {
        "price": price,
        "change_1d": float(close.iloc[-1] / close.iloc[-2] - 1) if len(close) > 1 else None,
    }
    total = risk.period_returns(prices["adj_close"])
    values.update({key: total[label] for key, label in RETURN_PERIODS.items()})
    tech_values, flags = _technical(prices)
    values.update(tech_values)
    values.update(_risk(prices, ctx))

    na: dict[str, str] = {}
    dps = dps_ttm(load_dividends(session, inst.id), last_ts)
    note = _fundamentals_note(session, inst)
    if note is None:
        renormalize_if_stale(session, inst)  # solo con respuestas guardadas
    ttm = load_financials(session, inst.id, "TTM") if note is None else None
    period_end: date | None = None
    zone: str | None = None
    if ttm is None or not ttm.periods:
        reason = note or "fundamentales no disponibles"
        ratios = {key: Metric.na(reason) for key in (*RATIO_KEYS, *EXTRA_KEYS)}
        ratios["dividend_yield"] = Metric(dps / price) if price > 0 else Metric.na("precio ≤ 0")
    else:
        period_end = ttm.periods[-1].period_end
        sic = profile.sic if profile else None
        financial = is_financial_company(sic)
        metrics_fy = load_metrics(session, inst.id, "FY")
        ratios = current_ratios(
            price=price,
            dps=dps,
            ttm=ttm,
            metrics_ttm=load_metrics(session, inst.id, "TTM"),
            metrics_fy=metrics_fy,
            financial=financial,
        )
        ratios["return_on_capital"] = return_on_capital(ttm.latest(), financial_company=financial)
        margins = [metrics_fy[d].get("operating_margin") for d in sorted(metrics_fy)[-5:]]
        ratios["operating_margin_stability"] = stability(
            [m.value if m else None for m in margins], min_points=STABILITY_MIN_YEARS
        )
        ensure_scores(session, inst.id, sic)
        f_scores = load_scores(session, inst.id).get(PIOTROSKI, [])
        if f_scores:
            last = f_scores[-1]
            ratios["piotroski"] = Metric(last.value, last.details.get("na_reason"))
        else:
            ratios["piotroski"] = Metric.na("faltan datos")
        z = current_altman(ttm.latest(), price=price, sic=sic, financial_company=financial)
        ratios["altman_z"] = Metric(z.value, z.na_reason)
        zone = z.zone
    for key, metric in ratios.items():
        values[key] = _num(metric.value)
        if values[key] is None and metric.na_reason:
            na[key] = metric.na_reason
    for key, value in values.items():
        if value is None and key not in na:
            na[key] = "historia insuficiente"

    return {
        "version": SNAPSHOT_VERSION,
        "as_of": last_ts.date().isoformat(),
        "sector": sector_for(profile.industry, profile.sic) if profile else None,
        "industry": (industry_label(profile.industry) or profile.sic_description)
        if profile
        else None,
        "fundamentals_period_end": period_end.isoformat() if period_end else None,
        "altman_zone": zone,
        "values": {k: _num(v) for k, v in values.items()},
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
    session: Session, instruments: Iterable[Instrument], ctx: SnapshotContext | None = None
) -> int:
    """Recalcula y guarda la foto de cada instrumento. Devuelve cuántas se guardaron."""
    ctx = ctx or load_context(session)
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
