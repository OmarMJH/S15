"""Riesgo y rendimiento (PLAN.md 1.7).

Convenciones (PLAN.md 1.2): 252 días hábiles por año; tasa libre de riesgo en porcentaje anual
(FRED `DTB3`), convertida a tasa diaria simple `r / 100 / 252`.
Los resultados que no se pueden calcular (historia corta, denominador cero) son `None`.
"""

import math
from dataclasses import dataclass
from datetime import date
from typing import cast

import numpy as np
import pandas as pd

TRADING_DAYS = 252

PERIODS: dict[str, pd.DateOffset] = {
    "1D": pd.DateOffset(days=1),
    "1S": pd.DateOffset(weeks=1),
    "1M": pd.DateOffset(months=1),
    "3M": pd.DateOffset(months=3),
    "6M": pd.DateOffset(months=6),
    "1A": pd.DateOffset(years=1),
    "3A": pd.DateOffset(years=3),
    "5A": pd.DateOffset(years=5),
    "10A": pd.DateOffset(years=10),
}


# Por debajo de esto, una desviación o varianza se considera cero (ruido de punto flotante).
_EPS = 1e-12


def _finite(value: float) -> float | None:
    return value if math.isfinite(value) else None


def daily_returns(prices: pd.Series) -> pd.Series:
    return prices.pct_change().dropna()


def daily_risk_free(rate_percent: pd.Series | float, index: pd.Index) -> pd.Series:
    """Tasa libre de riesgo diaria alineada a `index` (se arrastra el último valor conocido)."""
    if isinstance(rate_percent, int | float):
        return pd.Series(rate_percent / 100.0 / TRADING_DAYS, index=index)
    aligned = rate_percent.sort_index().reindex(index.union(rate_percent.index)).ffill()
    return (aligned.reindex(index) / 100.0 / TRADING_DAYS).fillna(0.0)


# --- Rendimientos ------------------------------------------------------------------------


def _price_on_or_before(prices: pd.Series, when: pd.Timestamp) -> float | None:
    sliced = prices.loc[:when]
    return None if sliced.empty else float(sliced.iloc[-1])


def period_returns(prices: pd.Series) -> dict[str, float | None]:
    """Rendimiento acumulado por periodo (1D … 10A y YTD) hasta el último dato.

    Si el periodo empieza antes del primer dato, el resultado es `None` (PLAN.md 5.5).
    Para rendimiento de precio se pasa `close`; para rendimiento total, `adj_close`.
    """
    prices = prices.dropna()
    out: dict[str, float | None] = {}
    if prices.empty:
        return {**dict.fromkeys(PERIODS), "YTD": None}
    last_date = prices.index[-1]
    last = float(prices.iloc[-1])
    first_date = prices.index[0]
    for label, offset in PERIODS.items():
        start = last_date - offset
        if label == "1D":
            base = float(prices.iloc[-2]) if len(prices) >= 2 else None
        else:
            base = _price_on_or_before(prices, start) if start >= first_date else None
        out[label] = (last / base - 1.0) if base else None
    year_start = pd.Timestamp(year=last_date.year, month=1, day=1) - pd.Timedelta(days=1)
    ytd_base = _price_on_or_before(prices, year_start) if year_start >= first_date else None
    out["YTD"] = (last / ytd_base - 1.0) if ytd_base else None
    return out


def cagr(start_value: float, end_value: float, years: float) -> float | None:
    """`(final / inicial)^(1/años) − 1`. N/A con valores ≤ 0 o sin tiempo transcurrido."""
    if years <= 0 or start_value <= 0 or end_value <= 0:
        return None
    return float((end_value / start_value) ** (1.0 / years) - 1.0)


def price_cagr(prices: pd.Series, years: int) -> float | None:
    prices = prices.dropna()
    if prices.empty:
        return None
    start = prices.index[-1] - pd.DateOffset(years=years)
    if start < prices.index[0]:
        return None
    base = _price_on_or_before(prices, start)
    return None if base is None else cagr(base, float(prices.iloc[-1]), years)


# --- Riesgo ------------------------------------------------------------------------------


def annualized_volatility(returns: pd.Series) -> float | None:
    returns = returns.dropna()
    if len(returns) < 2:
        return None
    return _finite(float(returns.std(ddof=1)) * math.sqrt(TRADING_DAYS))


def _resample_returns(prices: pd.Series, freq: str) -> pd.Series:
    if freq == "D":
        return daily_returns(prices)
    return prices.resample(freq).last().pct_change().dropna()


def returns_beta(
    returns: pd.Series, market_returns: pd.Series, *, min_observations: int = 2
) -> float | None:
    """`Cov(r, r_m) / Var(r_m)` sobre las fechas en común."""
    aligned = pd.concat([returns, market_returns], axis=1, join="inner").dropna()
    if len(aligned) < min_observations:
        return None
    var_m = float(aligned.iloc[:, 1].var(ddof=1))
    if not var_m > _EPS:
        return None
    return _finite(float(aligned.iloc[:, 0].cov(aligned.iloc[:, 1])) / var_m)


def beta(
    prices: pd.Series,
    market_prices: pd.Series,
    *,
    years: float = 5,
    freq: str = "W-FRI",
    min_observations: int = 104,
) -> float | None:
    """`Cov(r, r_m) / Var(r_m)` en los últimos `years` años; semanal por defecto (PLAN.md 1.7)."""
    joined = pd.concat([prices, market_prices], axis=1, join="inner").dropna()
    if joined.empty:
        return None
    start = joined.index[-1] - pd.DateOffset(days=round(365.25 * years))
    joined = joined.loc[joined.index > start]
    r = _resample_returns(joined.iloc[:, 0], freq)
    rm = _resample_returns(joined.iloc[:, 1], freq)
    return returns_beta(r, rm, min_observations=min_observations)


def annualized_return(returns: pd.Series) -> float | None:
    """Rendimiento anualizado geométrico de una serie de rendimientos diarios."""
    returns = returns.dropna()
    if returns.empty:
        return None
    growth = float(np.prod(1.0 + returns.to_numpy()))
    if growth <= 0:
        return None
    return float(growth ** (TRADING_DAYS / len(returns)) - 1.0)


def jensen_alpha(
    asset_return: float | None,
    market_return: float | None,
    risk_free: float | None,
    asset_beta: float | None,
) -> float | None:
    """`R − [R_f + β · (R_m − R_f)]`, con rendimientos anuales."""
    if asset_return is None or market_return is None or risk_free is None or asset_beta is None:
        return None
    return asset_return - (risk_free + asset_beta * (market_return - risk_free))


def sharpe(returns: pd.Series, risk_free_daily: pd.Series | float = 0.0) -> float | None:
    """`(R − R_f) / σ`, anualizado con rendimientos diarios en exceso."""
    excess = (returns - risk_free_daily).dropna()
    if len(excess) < 2:
        return None
    std = float(excess.std(ddof=1))
    if std <= _EPS:
        return None
    return _finite(float(excess.mean()) / std * math.sqrt(TRADING_DAYS))


def sortino(returns: pd.Series, risk_free_daily: pd.Series | float = 0.0) -> float | None:
    """`(R − R_f) / σ_bajista`; la desviación bajista solo usa los excesos negativos."""
    excess = (returns - risk_free_daily).dropna()
    if len(excess) < 2:
        return None
    downside = float(np.sqrt(np.mean(np.minimum(excess.to_numpy(), 0.0) ** 2)))
    if downside <= _EPS:
        return None
    return _finite(float(excess.mean()) / downside * math.sqrt(TRADING_DAYS))


def drawdown_series(prices: pd.Series) -> pd.Series:
    """Caída desde el máximo previo: `P_t / máx_{s≤t} P_s − 1` (gráfica *underwater*)."""
    prices = prices.dropna()
    return prices / prices.cummax() - 1.0


@dataclass(frozen=True)
class MaxDrawdown:
    value: float  # ≤ 0
    peak: date
    trough: date
    recovery: date | None  # None si no ha recuperado el máximo
    duration_days: int  # del máximo al mínimo, en días naturales
    recovery_days: int | None  # del mínimo a la recuperación


def max_drawdown(prices: pd.Series) -> MaxDrawdown | None:
    prices = prices.dropna()
    if len(prices) < 2:
        return None
    dd = drawdown_series(prices)
    trough_ts = cast(pd.Timestamp, dd.idxmin())
    value = float(dd.loc[trough_ts])
    peak_ts = cast(pd.Timestamp, prices.loc[:trough_ts].idxmax())
    after = prices.loc[trough_ts:]
    recovered = after[after >= prices.loc[peak_ts]]
    recovery_ts = pd.Timestamp(recovered.index[0]) if not recovered.empty and value < 0 else None
    return MaxDrawdown(
        value=value,
        peak=peak_ts.date(),
        trough=trough_ts.date(),
        recovery=recovery_ts.date() if recovery_ts is not None else None,
        duration_days=(trough_ts - peak_ts).days,
        recovery_days=(recovery_ts - trough_ts).days if recovery_ts is not None else None,
    )


def value_at_risk(returns: pd.Series, level: float = 0.95) -> float | None:
    """VaR histórico a 1 día: percentil `1 − level` de los rendimientos diarios."""
    returns = returns.dropna()
    if returns.empty:
        return None
    return float(np.quantile(returns.to_numpy(), 1.0 - level))


def conditional_value_at_risk(returns: pd.Series, level: float = 0.95) -> float | None:
    """CVaR: promedio de los rendimientos menores o iguales al VaR."""
    var = value_at_risk(returns, level)
    if var is None:
        return None
    tail = returns.dropna()
    tail = tail[tail <= var]
    return float(tail.mean()) if not tail.empty else None


def correlation(returns_a: pd.Series, returns_b: pd.Series) -> float | None:
    aligned = pd.concat([returns_a, returns_b], axis=1, join="inner").dropna()
    if len(aligned) < 3:
        return None
    value = float(aligned.iloc[:, 0].corr(aligned.iloc[:, 1]))
    return _finite(value)


# --- Series móviles y tablas -------------------------------------------------------------


def rolling_volatility(returns: pd.Series, window: int) -> pd.Series:
    return returns.rolling(window, min_periods=window).std(ddof=1) * math.sqrt(TRADING_DAYS)


def rolling_beta(returns: pd.Series, market_returns: pd.Series, window: int) -> pd.Series:
    aligned = pd.concat([returns, market_returns], axis=1, join="inner").dropna()
    r, rm = aligned.iloc[:, 0], aligned.iloc[:, 1]
    cov = r.rolling(window, min_periods=window).cov(rm)
    var = rm.rolling(window, min_periods=window).var(ddof=1)
    return cov / var.where(var > _EPS)


def rolling_sharpe(
    returns: pd.Series, window: int, risk_free_daily: pd.Series | float = 0.0
) -> pd.Series:
    excess = returns - risk_free_daily
    mean = excess.rolling(window, min_periods=window).mean()
    std = excess.rolling(window, min_periods=window).std(ddof=1)
    return mean / std.where(std > _EPS) * math.sqrt(TRADING_DAYS)


def monthly_returns(prices: pd.Series) -> pd.DataFrame:
    """Tabla año × mes (1–12) de rendimientos mensuales, para el heatmap."""
    prices = prices.dropna()
    if prices.empty:
        return pd.DataFrame()
    month_end = prices.resample("ME").last()
    rets = month_end.pct_change()
    # El primer mes se mide desde el primer precio disponible, no desde un mes previo inexistente.
    rets.iloc[0] = month_end.iloc[0] / prices.iloc[0] - 1.0
    idx = pd.DatetimeIndex(rets.index)
    frame = pd.DataFrame({"year": idx.year, "month": idx.month, "ret": rets.to_numpy()})
    return frame.pivot(index="year", columns="month", values="ret")
