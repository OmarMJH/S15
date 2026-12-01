"""Dashboard de mercado: índices, sectores, macro y curva de rendimientos (PLAN.md 1.14).

Todo sale de datos guardados. El job `precios_macro` descarga cada día los precios de los
índices y de los 11 ETFs sectoriales y las series de FRED; si falta alguno (la primera vez),
el dashboard lo lista como pendiente y el frontend lo pide uno por uno.
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal

import pandas as pd
from sqlalchemy.orm import Session

from app.analytics import risk
from app.normalization.sectors import SECTOR_ETFS
from app.services import company_data as cd
from app.services.macro import RISK_FREE_LONG, RISK_FREE_SHORT
from app.services.readers import load_macro, load_prices

INDICES: list[tuple[str, str]] = [
    ("SPY", "S&P 500"),
    ("QQQ", "Nasdaq 100"),
    ("DIA", "Dow Jones"),
    ("IWM", "Russell 2000"),
]
MARKET_SYMBOLS: list[str] = [s for s, _ in INDICES] + list(SECTOR_ETFS.values())
SECTOR_PERIODS = ("1D", "1S", "1M", "3M", "YTD", "1A")

Transform = Literal["level", "yoy", "qoq_annualized"]
Unit = Literal["percent", "index"]


@dataclass(frozen=True)
class MacroSpec:
    series_id: str
    label: str
    group: str
    unit: Unit  # "percent": la serie (o su transformación) está en %; "index": nivel
    transform: Transform = "level"
    note: str | None = None


MACRO: list[MacroSpec] = [
    MacroSpec("DFF", "Tasa de fondos federales", "tasas", "percent"),
    MacroSpec("DGS2", "Treasury a 2 años", "tasas", "percent"),
    MacroSpec("DGS10", "Treasury a 10 años", "tasas", "percent"),
    MacroSpec(
        "T10Y2Y",
        "Pendiente 10A − 2A",
        "tasas",
        "percent",
        note="Debajo de 0 la curva está invertida: suele anticipar recesiones.",
    ),
    MacroSpec(
        "CPIAUCSL",
        "Inflación (CPI, anual)",
        "economia",
        "percent",
        "yoy",
        note="Cambio del índice de precios al consumidor contra el mismo mes del año anterior.",
    ),
    MacroSpec("UNRATE", "Desempleo", "economia", "percent"),
    MacroSpec(
        "GDPC1",
        "PIB real (trimestral anualizado)",
        "economia",
        "percent",
        "qoq_annualized",
        note="Crecimiento del trimestre contra el anterior, llevado a tasa anual.",
    ),
    MacroSpec("VIXCLS", "VIX (volatilidad esperada)", "riesgo", "index"),
    MacroSpec(
        "BAMLH0A0HYM2",
        "Spread high yield",
        "riesgo",
        "percent",
        note=(
            "Prima de los bonos basura sobre los Treasuries. FRED solo da 3 años (licencia de ICE)."
        ),
    ),
    MacroSpec("DTWEXBGS", "Índice dólar amplio", "riesgo", "index"),
]
CURVE: list[tuple[str, str, float]] = [  # serie, etiqueta, años al vencimiento
    ("DGS1MO", "1M", 1 / 12),
    ("DGS3MO", "3M", 0.25),
    ("DGS6MO", "6M", 0.5),
    ("DGS1", "1A", 1),
    ("DGS2", "2A", 2),
    ("DGS5", "5A", 5),
    ("DGS10", "10A", 10),
    ("DGS30", "30A", 30),
]
ALL_SERIES: list[str] = list(
    dict.fromkeys(
        [RISK_FREE_SHORT, RISK_FREE_LONG, *(m.series_id for m in MACRO), *(c for c, _, _ in CURVE)]
    )
)
HISTORY_RANGES: dict[str, pd.DateOffset | None] = {
    "1A": pd.DateOffset(years=1),
    "5A": pd.DateOffset(years=5),
    "20A": pd.DateOffset(years=20),
}


def transform(series: pd.Series, how: Transform) -> pd.Series:
    """Serie lista para mostrar: nivel, cambio anual (%) o trimestral anualizado (%)."""
    series = series.dropna()
    if series.empty:
        return series
    if how == "yoy":
        monthly = series.resample("MS").last().dropna()
        return (monthly / monthly.shift(12) - 1).dropna() * 100
    if how == "qoq_annualized":
        quarterly = series.resample("QS").last().dropna()
        return ((quarterly / quarterly.shift(1)) ** 4 - 1).dropna() * 100
    return series


def value_on_or_before(series: pd.Series, when: pd.Timestamp) -> tuple[date, float] | None:
    sliced = series.loc[:when]
    if sliced.empty:
        return None
    return sliced.index[-1].date(), float(sliced.iloc[-1])


@dataclass(frozen=True)
class MacroPoint:
    date: date
    value: float


@dataclass(frozen=True)
class MacroView:
    spec: MacroSpec
    last: MacroPoint | None
    previous: MacroPoint | None  # observación anterior comparable (≈1 mes o la anterior)
    year_ago: MacroPoint | None
    history: list[MacroPoint]


def macro_view(session: Session, spec: MacroSpec, history_range: str) -> MacroView:
    shown = transform(load_macro(session, spec.series_id), spec.transform)
    if shown.empty:
        return MacroView(spec, None, None, None, [])
    last_ts = shown.index[-1]
    last = MacroPoint(last_ts.date(), float(shown.iloc[-1]))
    daily = spec.transform == "level" and len(shown) > 1 and (last_ts - shown.index[-2]).days < 10
    prev = (
        value_on_or_before(shown, last_ts - pd.DateOffset(months=1))
        if daily
        else ((shown.index[-2].date(), float(shown.iloc[-2])) if len(shown) > 1 else None)
    )
    year = value_on_or_before(shown, last_ts - pd.DateOffset(years=1))
    offset = HISTORY_RANGES[history_range]
    window = shown.loc[last_ts - offset :] if offset is not None else shown
    if daily and history_range != "1A":
        window = window.resample("W-FRI").last().dropna()
    return MacroView(
        spec=spec,
        last=last,
        previous=MacroPoint(*prev) if prev else None,
        year_ago=MacroPoint(*year) if year else None,
        history=[
            MacroPoint(d.date(), round(float(v), 4))
            for d, v in zip(pd.DatetimeIndex(window.index), window.to_numpy(), strict=True)
        ],
    )


@dataclass(frozen=True)
class CurvePoint:
    label: str
    years: float
    value: float | None


@dataclass(frozen=True)
class YieldCurve:
    as_of: date | None
    year_ago_date: date | None
    today: list[CurvePoint]
    year_ago: list[CurvePoint]


def yield_curve(session: Session) -> YieldCurve:
    """Rendimientos por vencimiento al último dato del 10 años y un año antes."""
    series = {sid: load_macro(session, sid) for sid, _, _ in CURVE}
    anchor = series["DGS10"]
    if anchor.empty:
        return YieldCurve(None, None, [], [])
    today = anchor.index[-1]
    before = today - pd.DateOffset(years=1)

    def points(when: pd.Timestamp) -> list[CurvePoint]:
        out = []
        for sid, label, years in CURVE:
            found = value_on_or_before(series[sid], when) if not series[sid].empty else None
            # Un dato de más de 10 días antes no es de la misma fecha.
            ok = found is not None and (when.date() - found[0]).days <= 10
            out.append(CurvePoint(label, years, found[1] if ok and found else None))
        return out

    return YieldCurve(today.date(), before.date(), points(today), points(before))


@dataclass(frozen=True)
class Quote:
    symbol: str
    name: str
    price: float | None
    as_of: date | None
    returns: dict[str, float | None]
    spark: list[float]


def quote(session: Session, symbol: str, name: str) -> Quote | None:
    """Precio y rendimiento total por periodo; `None` si aún no hay precios."""
    inst = cd.get_instrument(session, symbol)
    prices = load_prices(session, inst.id) if inst is not None else pd.DataFrame()
    if prices.empty:
        return None
    returns = risk.period_returns(prices["adj_close"])
    close = prices["close"]
    year = close.loc[close.index[-1] - pd.DateOffset(years=1) :]
    spark = [round(float(v), 4) for v in year.resample("W-FRI").last().dropna()]
    return Quote(
        symbol=symbol,
        name=name,
        price=float(close.iloc[-1]),
        as_of=close.index[-1].date(),
        returns={p: returns.get(p) for p in SECTOR_PERIODS},
        spark=spark,
    )
