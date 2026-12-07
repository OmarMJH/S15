"""Motor de backtesting (PLAN.md 1.15 y 3.3): simula una cartera que sigue pesos objetivo.

Convenciones:
- Una señal se calcula con el cierre de un día y se ejecuta en la apertura de la sesión
  siguiente: nunca se opera con un precio que la señal no conocía.
- Precios ajustados por splits y dividendos (la apertura con el factor `adj_close / close`
  del mismo día), así que los dividendos se reinvierten.
- Costo por operación: fracción del monto comprado o vendido (comisión más deslizamiento).
- El efectivo rinde la tasa diaria dada (T-bill a 3 meses), o nada si no hay.
- Se permiten fracciones de acción; sin apalancamiento ni ventas en corto: los pesos son
  ≥ 0 y suman como mucho 1 (el resto queda en efectivo).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd

from app.analytics import risk

Frequency = Literal["month", "quarter", "year"]
# Iteraciones para descontar el costo de la propia operación del valor a repartir.
COST_ITERATIONS = 8
# Por debajo de esto una posición se considera cerrada (residuos de punto flotante).
MIN_SHARES = 1e-12
Targets = Mapping[pd.Timestamp, Mapping[str, float]]


@dataclass(frozen=True)
class Trade:
    """Una posición desde que se abre hasta que se cierra (los rebalanceos no la cortan)."""

    ticker: str
    entry_date: date
    entry_price: float  # apertura ajustada
    exit_date: date | None  # None: sigue abierta al final
    exit_price: float  # apertura de salida, o último cierre si sigue abierta
    sessions: int  # sesiones con la posición

    @property
    def closed(self) -> bool:
        return self.exit_date is not None

    @property
    def return_(self) -> float:
        """Rendimiento del precio ajustado (con dividendos), sin costos."""
        return self.exit_price / self.entry_price - 1.0


@dataclass
class Simulation:
    equity: pd.Series  # valor al cierre de cada sesión
    invested: pd.Series  # fracción invertida al cierre
    trades: list[Trade] = field(default_factory=list)
    costs: float = 0.0  # pagado en total


def adjusted_open(prices: pd.DataFrame) -> pd.Series:
    """Apertura en la base de `adj_close`; sin apertura, el cierre ajustado del día."""
    factor = prices["adj_close"] / prices["close"]
    return (prices["open"] * factor).fillna(prices["adj_close"])


def period_ends(sessions: pd.DatetimeIndex, frequency: Frequency) -> list[pd.Timestamp]:
    """Última sesión de cada mes, trimestre o año."""
    if len(sessions) == 0:
        return []
    freq = {"month": "M", "quarter": "Q", "year": "Y"}[frequency]
    periods = sessions.to_period(freq)
    last = pd.Series(sessions, index=sessions).groupby(periods).max()
    return [pd.Timestamp(t) for t in last.to_numpy()]


def _solve_net_value(
    value: float, holdings: Mapping[str, float], weights: Mapping[str, float], cost: float
) -> float:
    """Valor después de pagar el costo de llegar a `weights` (punto fijo; converge rápido)."""
    net = value
    tickers = set(holdings) | set(weights)
    for _ in range(COST_ITERATIONS):
        traded = sum(abs(weights.get(k, 0.0) * net - holdings.get(k, 0.0)) for k in tickers)
        net = value - cost * traded
    return net


def simulate(
    open_: pd.DataFrame,
    close: pd.DataFrame,
    targets: Targets,
    *,
    capital: float,
    cost: float = 0.0,
    cash_rate: pd.Series | None = None,
) -> Simulation:
    """Cartera que empieza en efectivo y sigue `targets` ({fecha de señal: {ticker: peso}}).

    `open_` y `close`: precios ajustados por sesión (índice) y ticker (columnas); NaN donde no
    hay precio. Cada objetivo se ejecuta en la apertura siguiente a su fecha; uno nuevo
    reemplaza al anterior por completo (los tickers que no aparecen se venden).
    `cash_rate`: rendimiento diario del efectivo por sesión.
    """
    sessions = pd.DatetimeIndex(close.index)
    close_ff = close.ffill()
    open_ff = open_.fillna(close_ff.shift(1)).fillna(close_ff)
    rate = (
        cash_rate.reindex(sessions).fillna(0.0)
        if cash_rate is not None
        else pd.Series(0.0, index=sessions)
    )

    cash = float(capital)
    shares: dict[str, float] = {}
    opened: dict[str, tuple[date, float, int]] = {}  # ticker → (fecha, precio, sesión)
    trades: list[Trade] = []
    costs = 0.0
    pending: Mapping[str, float] | None = None
    equity = np.empty(len(sessions))
    invested = np.empty(len(sessions))

    for i, ts in enumerate(sessions):
        if i > 0:
            cash *= 1.0 + float(rate.iloc[i])
        if pending is not None:
            prices = open_ff.iloc[i]
            weights = {k: w for k, w in pending.items() if w > 0 and math.isfinite(prices[k])}
            holdings = {k: n * float(prices[k]) for k, n in shares.items()}
            value = cash + sum(holdings.values())
            net = _solve_net_value(value, holdings, weights, cost)
            costs += value - net
            new_shares = {k: w * net / float(prices[k]) for k, w in weights.items()}
            for k in set(shares) - set(new_shares):
                entry_date, entry_price, entry_i = opened.pop(k)
                trades.append(
                    Trade(k, entry_date, entry_price, ts.date(), float(prices[k]), i - entry_i)
                )
            for k in set(new_shares) - set(shares):
                opened[k] = (ts.date(), float(prices[k]), i)
            shares = {k: n for k, n in new_shares.items() if n > MIN_SHARES}
            cash = net - sum(w * net for w in weights.values())
            pending = None
        if ts in targets:
            pending = targets[ts]
        marks = close_ff.iloc[i]
        held = sum(n * float(marks[k]) for k, n in shares.items())
        equity[i] = cash + held
        invested[i] = held / equity[i] if equity[i] > 0 else 0.0

    last_i = len(sessions) - 1
    for k, (entry_date, entry_price, entry_i) in opened.items():
        trades.append(
            Trade(k, entry_date, entry_price, None, float(close_ff.iloc[-1][k]), last_i - entry_i)
        )
    trades.sort(key=lambda t: (t.entry_date, t.ticker))
    return Simulation(
        equity=pd.Series(equity, index=sessions),
        invested=pd.Series(invested, index=sessions),
        trades=trades,
        costs=costs,
    )


# --- Métricas ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Performance:
    final_value: float
    total_return: float
    cagr: float | None
    volatility: float | None
    sharpe: float | None
    max_drawdown: risk.MaxDrawdown | None


def performance(equity: pd.Series, risk_free_daily: pd.Series | float = 0.0) -> Performance:
    """CAGR, volatilidad, Sharpe y máximo drawdown de una curva de capital."""
    equity = equity.dropna()
    first, last = float(equity.iloc[0]), float(equity.iloc[-1])
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    returns = risk.daily_returns(equity)
    rf = risk_free_daily.reindex(returns.index) if isinstance(risk_free_daily, pd.Series) else 0.0
    return Performance(
        final_value=last,
        total_return=last / first - 1.0,
        cagr=risk.cagr(first, last, years),
        volatility=risk.annualized_volatility(returns),
        sharpe=risk.sharpe(returns, rf),
        max_drawdown=risk.max_drawdown(equity),
    )


@dataclass(frozen=True)
class TradeStats:
    trades: int
    closed: int
    win_rate: float | None  # de las cerradas
    average: float | None  # rendimiento promedio de las cerradas
    best: float | None
    worst: float | None
    exposure: float  # fracción de sesiones con alguna posición
    average_invested: float  # fracción invertida promedio


def trade_stats(sim: Simulation) -> TradeStats:
    closed = [t.return_ for t in sim.trades if t.closed]
    return TradeStats(
        trades=len(sim.trades),
        closed=len(closed),
        win_rate=sum(r > 0 for r in closed) / len(closed) if closed else None,
        average=float(np.mean(closed)) if closed else None,
        best=max(closed) if closed else None,
        worst=min(closed) if closed else None,
        exposure=float((sim.invested > 0).mean()) if len(sim.invested) else 0.0,
        average_invested=float(sim.invested.mean()) if len(sim.invested) else 0.0,
    )
