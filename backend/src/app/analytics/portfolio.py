"""Portafolio: posiciones, efectivo, dividendos y rendimiento (PLAN.md 1.15).

- **Splits:** cada operación se captura con la cantidad y el precio de ese día. Los precios y
  dividendos guardados están ajustados por splits, así que todo se lleva a "acciones de hoy":
  cantidad × factor, donde el factor es el producto de los splits posteriores a la operación.
- **Costo promedio:** una compra suma su importe y su comisión al costo; una venta saca la parte
  proporcional. Ganancia realizada = importe − comisión − costo promedio de lo vendido. Las
  compras de un día van antes que sus ventas (no se captura la hora).
- **Dividendos:** acciones en cartera el día previo a la fecha ex × dividendo por acción. Uno
  capturado a mano reemplaza al calculado.
- **Efectivo:** depósitos, retiros, ventas, dividendos y compras. Nunca es negativo: lo que falta
  para cubrir una compra cuenta como aportación implícita de ese día.
- **Rendimiento ponderado por tiempo (TWR):** `(V_t + retiros_t) / (V_{t−1} + aportaciones_t) − 1`
  por día, encadenado. No depende de cuándo entra o sale el dinero, así que se puede comparar con
  un índice. El **ponderado por dinero** (TIR) sí depende.

Las cantidades y los montos usan `Decimal`; las series diarias, `float` como el resto del análisis.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

import numpy as np
import pandas as pd

TransactionType = Literal["buy", "sell", "dividend", "deposit", "withdrawal"]

ZERO = Decimal(0)
CENT = Decimal("0.01")
# Un dividendo capturado con su fecha de pago corresponde a la última fecha ex de este plazo.
PAYMENT_WINDOW = timedelta(days=60)
# Debajo de esto no hay capital: el rendimiento del día no está definido.
MIN_CAPITAL = 0.005


@dataclass(frozen=True)
class Transaction:
    id: int
    type: TransactionType
    date: date
    symbol: str | None = None
    quantity: Decimal | None = None
    price: Decimal | None = None
    fees: Decimal = ZERO
    amount: Decimal | None = None


Splits = Sequence[tuple[date, Decimal]]
Dividends = Sequence[tuple[date, Decimal]]


@dataclass
class Position:
    symbol: str
    quantity: Decimal = ZERO  # en acciones de hoy
    cost: Decimal = ZERO  # de las acciones en cartera, con comisiones
    realized: Decimal = ZERO
    dividends: Decimal = ZERO
    opened: date | None = None  # primera compra desde la última vez que estuvo en cero

    @property
    def avg_cost(self) -> Decimal | None:
        return self.cost / self.quantity if self.quantity > 0 else None


@dataclass(frozen=True)
class Move:
    """Efecto de una operación: acciones de hoy (con signo), efectivo y precio ajustado."""

    date: date
    symbol: str
    quantity: Decimal
    cash: Decimal
    price: Decimal


@dataclass(frozen=True)
class Oversell:
    """Venta de más acciones de las que había, en acciones de esa fecha."""

    transaction_id: int
    date: date
    symbol: str
    requested: Decimal
    held: Decimal


@dataclass(frozen=True)
class DividendReceived:
    symbol: str
    date: date  # fecha ex; la capturada si no corresponde a ningún dividendo conocido
    shares: Decimal | None  # en acciones de hoy
    per_share: Decimal | None
    calculated: Decimal | None
    amount: Decimal
    transaction_id: int | None  # la captura manual que reemplaza (o agrega) el monto


@dataclass
class Ledger:
    positions: dict[str, Position] = field(default_factory=dict)
    moves: list[Move] = field(default_factory=list)
    dividends: list[DividendReceived] = field(default_factory=list)
    deposits: list[tuple[date, Decimal]] = field(default_factory=list)
    withdrawals: list[tuple[date, Decimal]] = field(default_factory=list)
    oversells: list[Oversell] = field(default_factory=list)
    realized: dict[int, Decimal] = field(default_factory=dict)  # por venta

    def event_dates(self) -> list[date]:
        return [
            *(m.date for m in self.moves),
            *(d.date for d in self.dividends),
            *(d for d, _ in self.deposits),
            *(d for d, _ in self.withdrawals),
        ]


def split_factor(splits: Splits, when: date) -> Decimal:
    """Acciones de hoy por cada acción de `when`. El día del split ya se opera ajustado."""
    factor = Decimal(1)
    for day, value in splits:
        if day > when:
            factor *= value
    return factor


def _tolerance(quantity: Decimal) -> Decimal:
    """Diferencia que se considera cero: los splits inversos dejan factores como 0.333333."""
    return max(Decimal("0.000001"), quantity * Decimal("0.00001"))


def _replay_trades(
    ledger: Ledger, position: Position, trades: list[Transaction], splits: Splits
) -> list[Move]:
    moves: list[Move] = []
    for tx in sorted(trades, key=lambda t: (t.date, t.type != "buy", t.id)):
        assert tx.quantity is not None
        assert tx.price is not None
        factor = split_factor(splits, tx.date)
        quantity, gross = tx.quantity * factor, tx.quantity * tx.price
        price = tx.price / factor
        if tx.type == "buy":
            if position.quantity == 0:
                position.opened = tx.date
            position.quantity += quantity
            position.cost += gross + tx.fees
            moves.append(Move(tx.date, position.symbol, quantity, -(gross + tx.fees), price))
            continue
        held = position.quantity
        if quantity > held + _tolerance(held):
            ledger.oversells.append(
                Oversell(tx.id, tx.date, position.symbol, tx.quantity, held / factor)
            )
        sold = held if quantity >= held - _tolerance(held) else quantity
        cost = position.cost * sold / held if held > 0 else ZERO
        gain = gross - tx.fees - cost
        position.quantity -= sold
        position.cost -= cost
        position.realized += gain
        if position.quantity == 0:
            position.cost, position.opened = ZERO, None
        ledger.realized[tx.id] = gain
        moves.append(Move(tx.date, position.symbol, -sold, gross - tx.fees, price))
    return moves


def _match_manual(
    manual: Sequence[Transaction], ex_dates: Sequence[date]
) -> tuple[dict[date, Transaction], list[Transaction]]:
    """Empata cada dividendo capturado con su fecha ex: la misma fecha o, si se capturó con la
    de pago, la última fecha ex libre dentro del plazo. Devuelve también los que no empatan."""
    matched: dict[date, Transaction] = {}
    rest: list[Transaction] = []
    ordered = sorted(manual, key=lambda t: (t.date, t.id))
    for tx in ordered:
        if tx.date in ex_dates and tx.date not in matched:
            matched[tx.date] = tx
        else:
            rest.append(tx)
    extra: list[Transaction] = []
    for tx in rest:
        options = [d for d in ex_dates if d not in matched and d <= tx.date <= d + PAYMENT_WINDOW]
        if options:
            matched[max(options)] = tx
        else:
            extra.append(tx)
    return matched, extra


def _receive_dividends(
    symbol: str, moves: Sequence[Move], manual: Sequence[Transaction], dividends: Dividends
) -> list[DividendReceived]:
    calculated: dict[date, tuple[Decimal, Decimal]] = {}
    for ex_date, per_share in dividends:
        shares = sum((m.quantity for m in moves if m.date < ex_date), ZERO)
        if shares > 0:
            calculated[ex_date] = (shares, per_share)
    matched, extra = _match_manual(manual, list(calculated))
    received = []
    for ex_date, (shares, per_share) in calculated.items():
        amount = (shares * per_share).quantize(CENT, ROUND_HALF_UP)
        tx = matched.get(ex_date)
        received.append(
            DividendReceived(
                symbol=symbol,
                date=ex_date,
                shares=shares,
                per_share=per_share,
                calculated=amount,
                amount=amount if tx is None or tx.amount is None else tx.amount,
                transaction_id=tx.id if tx else None,
            )
        )
    received += [
        DividendReceived(symbol, tx.date, None, None, None, tx.amount or ZERO, tx.id)
        for tx in extra
    ]
    return received


def replay(
    transactions: Sequence[Transaction],
    splits: Mapping[str, Splits],
    dividends: Mapping[str, Dividends],
) -> Ledger:
    """Reconstruye posiciones, efectivo y dividendos a partir de todas las transacciones."""
    ledger = Ledger()
    by_symbol: dict[str, list[Transaction]] = defaultdict(list)
    for tx in transactions:
        if tx.type == "deposit":
            ledger.deposits.append((tx.date, tx.amount or ZERO))
        elif tx.type == "withdrawal":
            ledger.withdrawals.append((tx.date, tx.amount or ZERO))
        else:
            assert tx.symbol is not None
            by_symbol[tx.symbol].append(tx)
    for symbol in sorted(by_symbol):
        position = ledger.positions[symbol] = Position(symbol)
        trades = [t for t in by_symbol[symbol] if t.type != "dividend"]
        manual = [t for t in by_symbol[symbol] if t.type == "dividend"]
        moves = _replay_trades(ledger, position, trades, splits.get(symbol, []))
        received = _receive_dividends(symbol, moves, manual, dividends.get(symbol, []))
        position.dividends = sum((d.amount for d in received), ZERO)
        ledger.moves += moves
        ledger.dividends += received
    ledger.moves.sort(key=lambda m: m.date)
    ledger.dividends.sort(key=lambda d: (d.date, d.symbol))
    return ledger


# --- Serie diaria y rendimiento ----------------------------------------------------------


def _prices(
    ledger: Ledger, closes: pd.DataFrame, index: pd.DatetimeIndex, symbols: list[str]
) -> pd.DataFrame:
    """Precio de cada día: el último cierre conocido. Donde no hay cierres (antes del primero),
    el precio de la operación."""
    known = closes.reindex(columns=symbols).astype("float64")
    prices = known.reindex(index.union(pd.DatetimeIndex(known.index))).ffill().reindex(index)
    values = prices.to_numpy(copy=True)
    for move in ledger.moves:
        cell = int(index.searchsorted(pd.Timestamp(move.date))), symbols.index(move.symbol)
        if np.isnan(values[cell]):
            values[cell] = float(move.price)
    return pd.DataFrame(values, index=index, columns=symbols).ffill()


def build_history(ledger: Ledger, closes: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.DataFrame:
    """Valor del portafolio por sesión, desde el primer movimiento.

    `closes`: cierres ajustados por splits (fecha × ticker). `calendar`: sesiones del benchmark.
    Columnas: `market`, `cash`, `value`, `contributions` (depósitos + implícitas), `implicit`,
    `withdrawals` y `ret` (rendimiento del día; nulo si no había capital). Un movimiento en fin
    de semana cuenta en la sesión siguiente; uno posterior al último cierre, en su fecha.
    """
    columns = ["market", "cash", "value", "contributions", "implicit", "withdrawals", "ret"]
    events = ledger.event_dates()
    if not events:
        return pd.DataFrame(columns=columns, index=pd.DatetimeIndex([]), dtype="float64")
    start = pd.Timestamp(min(events))
    sessions = calendar.union(pd.DatetimeIndex(closes.index))
    sessions = sessions[sessions >= start]
    last = sessions[-1] if len(sessions) else start - pd.Timedelta(days=1)
    later = pd.DatetimeIndex(sorted({pd.Timestamp(d) for d in events if pd.Timestamp(d) > last}))
    index = sessions.union(later)

    def row(day: date) -> int:
        return int(index.searchsorted(pd.Timestamp(day)))

    symbols = sorted(ledger.positions)
    held = np.zeros((len(index), len(symbols)))
    column = {s: i for i, s in enumerate(symbols)}
    flow: dict[int, Decimal] = defaultdict(Decimal)
    deposits: dict[int, Decimal] = defaultdict(Decimal)
    withdrawals: dict[int, Decimal] = defaultdict(Decimal)
    for move in ledger.moves:
        held[row(move.date), column[move.symbol]] += float(move.quantity)
        flow[row(move.date)] += move.cash
    for dividend in ledger.dividends:
        flow[row(dividend.date)] += dividend.amount
    for day, amount in ledger.deposits:
        deposits[row(day)] += amount
    for day, amount in ledger.withdrawals:
        withdrawals[row(day)] += amount

    cash = np.zeros(len(index))
    implicit = np.zeros(len(index))
    balance = ZERO
    for i in range(len(index)):
        balance += flow.get(i, ZERO) + deposits.get(i, ZERO) - withdrawals.get(i, ZERO)
        if balance < 0:
            implicit[i] = float(-balance)
            balance = ZERO
        cash[i] = float(balance)

    quantities = pd.DataFrame(held, index=index, columns=symbols).cumsum()
    quantities = quantities.mask(quantities.abs() < 1e-9, 0.0)
    prices = _prices(ledger, closes, index, symbols)
    market = (quantities * prices.where(quantities != 0, 0.0)).sum(axis=1).to_numpy()
    value = market + cash
    contributed = implicit + np.array([float(deposits.get(i, ZERO)) for i in range(len(index))])
    withdrawn = np.array([float(withdrawals.get(i, ZERO)) for i in range(len(index))])
    base = np.concatenate([[0.0], value[:-1]]) + contributed
    with np.errstate(divide="ignore", invalid="ignore"):
        ret = np.where(base > MIN_CAPITAL, (value + withdrawn) / base - 1.0, np.nan)
    return pd.DataFrame(
        {
            "market": market,
            "cash": cash,
            "value": value,
            "contributions": contributed,
            "implicit": implicit,
            "withdrawals": withdrawn,
            "ret": ret,
        },
        index=index,
    )


def twr_index(history: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.Series:
    """Rendimiento ponderado por tiempo en base 100, desde la sesión previa al primer día."""
    if history.empty:
        return pd.Series(dtype="float64")
    first = history.index[0]
    before = calendar[calendar < first]
    base_day = before[-1] if len(before) else first - pd.Timedelta(days=1)
    growth = np.cumprod(1.0 + history["ret"].fillna(0.0).to_numpy())
    index = pd.DatetimeIndex([base_day, *history.index])
    return pd.Series(100.0 * np.concatenate([[1.0], growth]), index=index)


def constant_mix_returns(prices: pd.DataFrame, weights: Mapping[str, float]) -> pd.Series:
    """Rendimiento diario de una mezcla fija de activos, rebalanceada cada día.

    `weights`: peso de cada columna sobre el total; lo que falta para 1 es efectivo y no rinde.
    Si un activo no tiene dato en un día (empezó a cotizar después), su peso se reparte entre los
    demás en proporción. Los días sin ningún dato se omiten.
    """
    returns = prices[list(weights)].pct_change(fill_method=None)
    share = pd.Series(weights, dtype="float64")
    available = returns.notna().mul(share, axis=1).sum(axis=1)
    weighted = returns.mul(share, axis=1).sum(axis=1)
    return (weighted / available.where(available > 0) * float(share.sum())).dropna()


def index_of(returns: pd.Series) -> pd.Series:
    """Índice en base 100 que empieza un día antes del primer rendimiento."""
    if returns.empty:
        return pd.Series(dtype="float64")
    base = returns.index[0] - pd.Timedelta(days=1)
    growth = 100.0 * np.cumprod(1.0 + returns.to_numpy())
    return pd.Series([100.0, *growth], index=pd.DatetimeIndex([base, *returns.index]))


def xirr(flows: Sequence[tuple[date, float]]) -> float | None:
    """TIR anual con fechas reales: la tasa que hace cero el valor presente de los flujos.

    Aportaciones en negativo; retiros y valor final en positivo. `None` si no hay solución.
    """
    if not any(v < 0 for _, v in flows) or not any(v > 0 for _, v in flows):
        return None
    first = min(d for d, _ in flows)
    years = np.array([(d - first).days / 365.0 for d, _ in flows])
    amounts = np.array([v for _, v in flows])

    def npv(rate: float) -> float:
        return float(np.sum(amounts / (1.0 + rate) ** years))

    low, high = -0.9999, 1.0
    while npv(high) > 0 and high < 1e6:
        high *= 2
    if npv(low) * npv(high) > 0:
        return None
    for _ in range(200):
        middle = (low + high) / 2
        if npv(low) * npv(middle) <= 0:
            high = middle
        else:
            low = middle
    return (low + high) / 2


def history_flows(history: pd.DataFrame) -> list[tuple[date, float]]:
    """Flujos para la TIR: aportaciones (−), retiros (+) y el valor de hoy (+)."""
    if history.empty:
        return []
    net = history["withdrawals"] - history["contributions"]
    flows = [(d.date(), float(v)) for d, v in net.items() if v != 0]  # type: ignore[attr-defined]
    return [*flows, (history.index[-1].date(), float(history["value"].iloc[-1]))]
