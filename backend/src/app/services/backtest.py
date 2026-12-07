"""Backtesting (PLAN.md 1.15 y 3.3): cruce de medias de un ticker y screener con rebalanceo.

- Cada señal usa solo lo que se sabía al cierre de su fecha: precios hasta ese día y los
  fundamentales point-in-time (`services.pit`) de los filings presentados antes.
- El screener evalúa los mismos campos que la lista (`services.snapshot`), con los mismos
  filtros y el mismo orden; el ranking Magic Formula se calcula dentro del universo.
- Se compara contra SPY y contra la alternativa pasiva: comprar y mantener el ticker (cruce de
  medias) o el universo igual ponderado con los mismos rebalanceos (screener).
- Sesgos que no se corrigen y se avisan: el universo son tickers que cotizan hoy (los que
  quebraron o se deslistaron no aparecen), la lista de interés se eligió sabiendo cómo les fue,
  y el sector y las etiquetas son los de hoy.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal

import pandas as pd
from sqlalchemy.orm import Session

from app.analytics import backtest as bt
from app.analytics import risk, technical
from app.analytics.screener import ScreenItem, matches, sort_items, with_rankings
from app.api.labels import RATIO_GROUPS
from app.db.models import CompanyProfile, Instrument
from app.normalization.sectors import sector_for
from app.providers.registry import Providers
from app.services import company_data as cd
from app.services import pit
from app.services import watchlist as wl
from app.services.macro import RISK_FREE_SHORT
from app.services.ratios import dps_ttm
from app.services.readers import load_dividends, load_macro, load_prices
from app.services.snapshot import (
    EXTRA_KEYS,
    FLAG_KEYS,
    NEWS_KEYS,
    RETURN_PERIODS,
    RETURNS,
    RISK,
    RISK_KEYS,
    TECHNICAL,
    TECHNICAL_KEYS,
    SnapshotContext,
    fundamental_ratios,
    load_context,
    merge_values,
    price_values,
)

DEFAULT_YEARS = 10
MIN_SESSIONS = 20
MAX_TICKERS = 40
# Historia que se usa para los campos de precio en cada fecha (rendimiento y beta a 5 años).
PRICE_WINDOW = pd.DateOffset(years=6)
# Un ticker sin precio en los últimos días antes de la señal no se evalúa (suspendido).
STALE_PRICE = timedelta(days=10)
FUNDAMENTAL_FIELDS = frozenset(
    {key for _, _, items in RATIO_GROUPS for key, _, _ in items}
    | set(EXTRA_KEYS)
    | {"magic_formula_rank"}
)
FIELD_GROUPS = {
    **dict.fromkeys(RETURN_PERIODS, RETURNS),
    **dict.fromkeys((*TECHNICAL_KEYS, *FLAG_KEYS), TECHNICAL),
    **dict.fromkeys(RISK_KEYS, RISK),
}
FREQUENCY_LABELS = {"month": "mensual", "quarter": "trimestral", "year": "anual"}
NA_NO_FILINGS = "sin filings presentados antes de esta fecha"


class InvalidBacktest(ValueError):
    """Parámetros que no permiten correr el backtest (se explica en el mensaje)."""


@dataclass(frozen=True)
class Common:
    start: date | None
    end: date | None
    capital: float
    cost: float  # fracción por operación (0.001 = 0.1 %)


@dataclass(frozen=True)
class SmaRequest:
    common: Common
    ticker: str
    fast: int
    slow: int


@dataclass(frozen=True)
class ScreenRequest:
    common: Common
    universe: Literal["watchlist", "tickers"]
    tickers: tuple[str, ...]
    filters: Sequence[Mapping[str, Any]]
    sort_field: str | None
    sort_desc: bool
    max_positions: int | None
    frequency: bt.Frequency
    label: str | None = None


@dataclass(frozen=True)
class Line:
    """Una curva de capital: la estrategia o una comparación."""

    key: str
    label: str
    equity: pd.Series
    performance: bt.Performance


@dataclass(frozen=True)
class Pick:
    ticker: str
    value: float | None  # el del campo de orden, si hay
    filed: date | None  # filing cuyos fundamentales se usaron


@dataclass(frozen=True)
class Rebalance:
    signal: date
    executed: date | None
    evaluated: int
    passed: int
    picks: list[Pick]


@dataclass
class BacktestResult:
    kind: Literal["sma_cross", "screen"]
    title: str
    start: date
    end: date
    capital: float
    cost: float
    lines: list[Line]
    drawdown: pd.Series
    stats: bt.TradeStats
    trades: list[bt.Trade]
    rebalances: list[Rebalance] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    pit_computed: int = 0
    costs: float = 0.0  # pagados por la estrategia, en USD


# --- Datos comunes -----------------------------------------------------------------------


def _ticker(session: Session, providers: Providers, symbol: str, now: datetime) -> Instrument:
    """Instrumento con precios al día (los descarga si es nuevo, como la ficha)."""
    inst = cd.ensure_instrument(session, providers, symbol, now)
    cd.ensure_prices(session, providers, inst, now)  # NoData si no hay ningún precio
    return inst


def _sessions(calendar: pd.DatetimeIndex, common: Common, first: pd.Timestamp) -> pd.DatetimeIndex:
    """Sesiones del backtest: del inicio pedido (o hace 10 años) al fin pedido (o el último)."""
    end = pd.Timestamp(common.end) if common.end else calendar[-1]
    start = pd.Timestamp(common.start) if common.start else end - pd.DateOffset(years=DEFAULT_YEARS)
    if start >= end:
        raise InvalidBacktest("El inicio tiene que ser anterior al fin")
    sessions = calendar[(calendar >= max(start, first)) & (calendar <= end)]
    if len(sessions) < MIN_SESSIONS:
        raise InvalidBacktest(
            f"El periodo tiene {len(sessions)} sesiones con datos; hacen falta al menos "
            f"{MIN_SESSIONS}"
        )
    return sessions


def _frames(
    prices: Mapping[str, pd.DataFrame], sessions: pd.DatetimeIndex
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Aperturas y cierres ajustados por ticker, alineados a las sesiones del backtest."""
    opens = {t: bt.adjusted_open(p).reindex(sessions) for t, p in prices.items()}
    closes = {t: p["adj_close"].reindex(sessions) for t, p in prices.items()}
    return pd.DataFrame(opens, index=sessions), pd.DataFrame(closes, index=sessions)


def _cash_rate(session: Session, sessions: pd.DatetimeIndex) -> tuple[pd.Series, str | None]:
    rate = load_macro(session, RISK_FREE_SHORT)
    if rate.empty:
        note = "Sin la tasa del T-bill (falta FRED): el efectivo no rinde y el Sharpe usa 0 %."
        return pd.Series(0.0, index=sessions), note
    return risk.daily_risk_free(rate, sessions), None


def _line(key: str, label: str, sim: bt.Simulation, rf: pd.Series) -> tuple[Line, bt.Simulation]:
    return Line(key, label, sim.equity, bt.performance(sim.equity, rf)), sim


def _first_price(prices: pd.DataFrame) -> pd.Timestamp:
    return pd.Timestamp(prices.index[0])


# --- Cruce de medias ---------------------------------------------------------------------


def run_sma(
    session: Session, providers: Providers, req: SmaRequest, now: datetime
) -> BacktestResult:
    """Comprado mientras la SMA rápida está arriba de la lenta; en efectivo si no."""
    if not 2 <= req.fast < req.slow:
        raise InvalidBacktest("La SMA rápida tiene que ser más corta que la lenta (y de 2 o más)")
    inst = _ticker(session, providers, req.ticker, now)
    bench = _ticker(session, providers, cd.BENCHMARK, now)
    prices = load_prices(session, inst.id)
    spy = load_prices(session, bench.id)
    sessions = _sessions(pd.DatetimeIndex(spy.index), req.common, _first_price(prices))
    warnings: list[str] = []
    if req.common.start and sessions[0] > pd.Timestamp(req.common.start) + timedelta(days=7):
        warnings.append(
            f"{inst.symbol} tiene precios desde {sessions[0].date().isoformat()}: el backtest "
            "empieza ahí."
        )

    adj = prices["adj_close"]
    fast, slow = technical.sma(adj, req.fast), technical.sma(adj, req.slow)
    known = slow.notna() & fast.notna()
    signal = (fast > slow).where(known).reindex(sessions, method="ffill")
    missing = int(signal.isna().sum())
    if missing:
        warnings.append(
            f"La SMA {req.slow} necesita {req.slow} sesiones de historia: las primeras "
            f"{missing} sesiones del backtest quedan en efectivo."
        )
    held = signal.fillna(False).astype(bool)
    changes = held.ne(held.shift())
    targets = {ts: ({inst.symbol: 1.0} if bool(held.loc[ts]) else {}) for ts in held.index[changes]}

    tickers = {inst.symbol: prices, cd.BENCHMARK: spy}
    opens, closes = _frames(tickers, sessions)
    rf, note = _cash_rate(session, sessions)
    if note:
        warnings.append(note)
    day0 = sessions[0]

    def simulate(targets: bt.Targets) -> bt.Simulation:
        return bt.simulate(
            opens,
            closes,
            targets,
            capital=req.common.capital,
            cost=req.common.cost,
            cash_rate=rf,
        )

    strategy, sim = _line(
        "strategy",
        f"Cruce {req.fast}/{req.slow}",
        simulate(targets),
        rf,
    )
    hold, _ = _line(
        "buy_hold",
        f"Comprar y mantener {inst.symbol}",
        simulate({day0: {inst.symbol: 1.0}}),
        rf,
    )
    lines = [strategy, hold]
    if inst.symbol != cd.BENCHMARK:
        spy_line, _ = _line("benchmark", "SPY", simulate({day0: {cd.BENCHMARK: 1.0}}), rf)
        lines.append(spy_line)
    return BacktestResult(
        kind="sma_cross",
        title=f"Cruce de la SMA {req.fast} y la SMA {req.slow} en {inst.symbol}",
        start=sessions[0].date(),
        end=sessions[-1].date(),
        capital=req.common.capital,
        cost=req.common.cost,
        lines=lines,
        drawdown=risk.drawdown_series(sim.equity),
        stats=bt.trade_stats(sim),
        trades=sim.trades,
        costs=sim.costs,
        warnings=warnings,
    )


# --- Screener con rebalanceo -------------------------------------------------------------


@dataclass
class _Member:
    inst: Instrument
    prices: pd.DataFrame
    dividends: pd.Series
    sic: str | None
    sector: str | None
    tags: tuple[str, ...]
    history: pit.PitHistory | None
    no_fundamentals: str | None


def _needs(req: ScreenRequest) -> tuple[set[str], bool]:
    """Grupos de campos de precio y si hacen falta fundamentales."""
    fields = {f["field"] for f in req.filters if f["kind"] in ("range", "flag")}
    if req.sort_field:
        fields.add(req.sort_field)
    zone = any(f["kind"] == "in" and f["field"] == "altman_zone" for f in req.filters)
    groups = {FIELD_GROUPS[f] for f in fields if f in FIELD_GROUPS}
    return groups, zone or bool(fields & FUNDAMENTAL_FIELDS)


def _universe(
    session: Session, providers: Providers, req: ScreenRequest, now: datetime
) -> list[tuple[Instrument, tuple[str, ...]]]:
    tags = {e.instrument.id: tuple(str(t) for t in e.tag_ids) for e in wl.entries(session)}
    if req.universe == "watchlist":
        members = wl.watchlist_instruments(session)
        if not members:
            raise InvalidBacktest("La lista de interés está vacía: agrega tickers o elige otros")
    else:
        symbols = list(dict.fromkeys(cd.normalize_symbol(t) for t in req.tickers))
        if not symbols:
            raise InvalidBacktest("Escribe al menos un ticker")
        if len(symbols) > MAX_TICKERS:
            raise InvalidBacktest(f"El universo admite hasta {MAX_TICKERS} tickers")
        members = [_ticker(session, providers, s, now) for s in symbols]
        for inst in members:
            if inst.type != "etf":
                cd.ensure_fundamentals(session, providers, inst, now)
        session.commit()
    return [(inst, tags.get(inst.id, ())) for inst in members]


def _evaluate(
    members: Sequence[_Member],
    day: pd.Timestamp,
    ctx: SnapshotContext,
    groups: set[str],
    fundamentals: bool,
    magic: bool,
) -> tuple[list[ScreenItem], dict[str, date | None]]:
    """Lo que el screener habría visto al cierre de `day`."""
    snaps: dict[int, dict[str, Any]] = {}
    filed: dict[str, date | None] = {}
    day_ctx = SnapshotContext(ctx.bench_adj.loc[:day], ctx.risk_free.loc[:day])
    for m in members:
        prices = m.prices.loc[:day]
        if prices.empty or prices.index[-1] < day - STALE_PRICE:
            continue
        values, flags = price_values(prices.loc[day - PRICE_WINDOW :], day_ctx, groups)
        ratios: dict[str, Any] = {}
        zone = None
        if fundamentals:
            price = values["price"]
            assert price is not None
            inputs, state = (None, None)
            if m.history is not None:
                inputs, state = m.history.inputs_on(day.date())
            reason = m.no_fundamentals or ("faltan datos" if state else NA_NO_FILINGS)
            ratios, zone = fundamental_ratios(
                price=price,
                dps=dps_ttm(m.dividends.loc[:day], day),
                inputs=inputs,
                reason=reason,
                sic=m.sic,
            )
            filed[m.inst.symbol] = state.filed if state and inputs else None
        merged, na = merge_values(values, ratios)
        snaps[m.inst.id] = {
            "ticker": m.inst.symbol,
            "values": merged,
            "na": na,
            "flags": flags,
            "sector": m.sector,
            "altman_zone": zone,
            "tags": m.tags,
        }
    if magic:
        snaps = with_rankings(snaps)
    items = [
        ScreenItem(
            ticker=s["ticker"],
            values=s["values"],
            flags=s["flags"],
            sector=s["sector"],
            altman_zone=s["altman_zone"],
            tags=s["tags"],
        )
        for s in snaps.values()
    ]
    return items, filed


def run_screen(
    session: Session, providers: Providers, req: ScreenRequest, now: datetime
) -> BacktestResult:
    """Cada periodo compra, en partes iguales, lo que pasa los filtros (o los N primeros)."""
    if not req.filters:
        raise InvalidBacktest("Agrega al menos un filtro: sin filtros es el universo completo")
    if req.max_positions is not None and not req.sort_field:
        raise InvalidBacktest("Para quedarse con los N primeros hace falta un orden")
    used = {f["field"] for f in req.filters} | {req.sort_field}
    if used & set(NEWS_KEYS):
        raise InvalidBacktest(
            "El sentimiento de noticias no tiene historia (las noticias se guardan 90 días):"
            " quita ese filtro u orden para el backtesting"
        )
    universe = _universe(session, providers, req, now)
    bench = _ticker(session, providers, cd.BENCHMARK, now)
    spy = load_prices(session, bench.id)
    groups, fundamentals = _needs(req)
    magic = req.sort_field == "magic_formula_rank" or any(
        f.get("field") == "magic_formula_rank" for f in req.filters
    )

    members: list[_Member] = []
    computed = 0
    for inst, tags in universe:
        prices = load_prices(session, inst.id)
        if prices.empty:
            continue
        profile = session.get(CompanyProfile, inst.id)
        history = None
        reason = None
        if fundamentals:
            refreshed = pit.refresh(session, inst)
            session.commit()
            computed += refreshed.computed
            reason = refreshed.reason
            history = pit.load_history(session, inst.id) if reason is None else None
        members.append(
            _Member(
                inst=inst,
                prices=prices,
                dividends=load_dividends(session, inst.id),
                sic=profile.sic if profile else None,
                sector=sector_for(profile.industry, profile.sic) if profile else None,
                tags=tags,
                history=history,
                no_fundamentals=reason,
            )
        )
    if not members:
        raise InvalidBacktest("Ningún ticker del universo tiene precios")
    first = min(_first_price(m.prices) for m in members)
    sessions = _sessions(pd.DatetimeIndex(spy.index), req.common, first)

    ctx = load_context(session)
    ends = bt.period_ends(sessions, req.frequency)
    signals = [sessions[0], *(d for d in ends if d > sessions[0])]
    targets: dict[pd.Timestamp, dict[str, float]] = {}
    equal: dict[pd.Timestamp, dict[str, float]] = {}
    rebalances: list[Rebalance] = []
    positions = list(sessions)
    for day in signals:
        items, filed = _evaluate(members, day, ctx, groups, fundamentals, magic)
        passed = [i for i in items if all(matches(i, f) for f in req.filters)]
        if req.sort_field:
            passed = sort_items(passed, req.sort_field, req.sort_desc)
        chosen = passed[: req.max_positions] if req.max_positions else passed
        targets[day] = {i.ticker: 1.0 / len(chosen) for i in chosen}
        equal[day] = {i.ticker: 1.0 / len(items) for i in items} if items else {}
        i = positions.index(day)
        rebalances.append(
            Rebalance(
                signal=day.date(),
                executed=positions[i + 1].date() if i + 1 < len(positions) else None,
                evaluated=len(items),
                passed=len(passed),
                picks=[
                    Pick(
                        i.ticker,
                        i.values.get(req.sort_field) if req.sort_field else None,
                        filed.get(i.ticker),
                    )
                    for i in chosen
                ],
            )
        )

    price_map = {m.inst.symbol: m.prices for m in members}
    price_map.setdefault(cd.BENCHMARK, spy)
    opens, closes = _frames(price_map, sessions)
    rf, note = _cash_rate(session, sessions)

    def simulate(targets: bt.Targets) -> bt.Simulation:
        return bt.simulate(
            opens,
            closes,
            targets,
            capital=req.common.capital,
            cost=req.common.cost,
            cash_rate=rf,
        )

    freq = FREQUENCY_LABELS[req.frequency]
    strategy, sim = _line("strategy", req.label or "Screener", simulate(targets), rf)
    universe_line, _ = _line(
        "universe",
        "Universo igual ponderado",
        simulate(equal),
        rf,
    )
    spy_line, _ = _line(
        "benchmark",
        "SPY",
        simulate({sessions[0]: {cd.BENCHMARK: 1.0}}),
        rf,
    )
    warnings = _screen_warnings(req, members, fundamentals, sessions)
    if not sim.trades:
        warnings.insert(
            0,
            "Ningún ticker pasó los filtros en ninguna fecha: la estrategia se quedó en efectivo.",
        )
    if note:
        warnings.append(note)
    top = f", los {req.max_positions} primeros" if req.max_positions else ""
    return BacktestResult(
        kind="screen",
        title=f"{req.label or 'Screener'}: rebalanceo {freq}{top}, en partes iguales",
        start=sessions[0].date(),
        end=sessions[-1].date(),
        capital=req.common.capital,
        cost=req.common.cost,
        lines=[strategy, universe_line, spy_line],
        drawdown=risk.drawdown_series(sim.equity),
        stats=bt.trade_stats(sim),
        trades=sim.trades,
        costs=sim.costs,
        rebalances=rebalances,
        warnings=warnings,
        pit_computed=computed,
    )


def _screen_warnings(
    req: ScreenRequest,
    members: Sequence[_Member],
    fundamentals: bool,
    sessions: pd.DatetimeIndex,
) -> list[str]:
    out = [
        "Solo entran tickers que cotizan hoy: las empresas que quebraron o dejaron de cotizar "
        "no aparecen, y eso mejora el resultado (sesgo de supervivencia)."
    ]
    if req.universe == "watchlist":
        out.append(
            "El universo es tu lista de interés de hoy, elegida sabiendo cómo les fue: "
            "compara contra el universo igual ponderado, no solo contra SPY."
        )
    late = [
        f"{m.inst.symbol} ({_first_price(m.prices).date().isoformat()})"
        for m in members
        if _first_price(m.prices) > sessions[0]
    ]
    if late:
        out.append("Entran cuando empiezan a cotizar: " + ", ".join(late) + ".")
    if fundamentals:
        missing = sorted(
            f"{m.inst.symbol} ({m.no_fundamentals})" for m in members if m.no_fundamentals
        )
        if missing:
            out.append(
                "Sin fundamentales, no pasan los filtros que los usan: " + "; ".join(missing) + "."
            )
        out.append(
            "Los fundamentales son los de los 10-K y 10-Q presentados antes de cada fecha, "
            "con sus valores originales; el sector y las etiquetas son los de hoy."
        )
    return out
