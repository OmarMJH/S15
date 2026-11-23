"""Lectura de datos guardados a estructuras de pandas para analytics y la API."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    CorporateAction,
    Financial,
    FundamentalMetric,
    MacroObservation,
    PriceDaily,
)

PRICE_COLUMNS = ["open", "high", "low", "close", "adj_close", "volume"]


def load_prices(session: Session, instrument_id: int) -> pd.DataFrame:
    """Precios diarios con índice de fechas; vacío si no hay datos."""
    rows = session.execute(
        select(
            PriceDaily.date,
            PriceDaily.open,
            PriceDaily.high,
            PriceDaily.low,
            PriceDaily.close,
            PriceDaily.adj_close,
            PriceDaily.volume,
        )
        .where(PriceDaily.instrument_id == instrument_id)
        .order_by(PriceDaily.date)
    ).all()
    frame = pd.DataFrame(rows, columns=["date", *PRICE_COLUMNS])
    if frame.empty:
        return pd.DataFrame(columns=PRICE_COLUMNS, index=pd.DatetimeIndex([], name="date"))
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.set_index("date")
    for col in ("open", "high", "low", "close", "adj_close"):
        frame[col] = frame[col].astype("float64")
    frame["volume"] = frame["volume"].astype("float64")
    return frame


def load_dividends(session: Session, instrument_id: int) -> pd.Series:
    rows = session.execute(
        select(CorporateAction.date, CorporateAction.value)
        .where(CorporateAction.instrument_id == instrument_id, CorporateAction.type == "dividend")
        .order_by(CorporateAction.date)
    ).all()
    if not rows:
        return pd.Series(dtype="float64")
    return pd.Series(
        [v for _, v in rows], index=pd.to_datetime([d for d, _ in rows]), dtype="float64"
    )


def load_macro(session: Session, series_id: str) -> pd.Series:
    rows = session.execute(
        select(MacroObservation.date, MacroObservation.value)
        .where(MacroObservation.series_id == series_id)
        .order_by(MacroObservation.date)
    ).all()
    if not rows:
        return pd.Series(dtype="float64")
    return pd.Series(
        [v for _, v in rows], index=pd.to_datetime([d for d, _ in rows]), dtype="float64"
    )


@dataclass(frozen=True)
class Period:
    period_end: date
    period_start: date | None
    fiscal_year: int
    fiscal_quarter: int | None
    filed: date | None


@dataclass
class FinancialTable:
    """Estados financieros de un tipo de periodo: periodos ordenados y valores por concepto."""

    periods: list[Period]
    values: dict[date, dict[str, float]]
    derived: dict[date, set[str]]

    def latest(self) -> dict[str, float]:
        return self.values[self.periods[-1].period_end] if self.periods else {}

    def at(self, period_end: date) -> dict[str, float]:
        return self.values.get(period_end, {})


def load_financials(session: Session, instrument_id: int, period_type: str) -> FinancialTable:
    rows = session.scalars(
        select(Financial)
        .where(Financial.instrument_id == instrument_id, Financial.period_type == period_type)
        .order_by(Financial.period_end)
    ).all()
    periods: dict[date, Period] = {}
    values: dict[date, dict[str, float]] = defaultdict(dict)
    derived: dict[date, set[str]] = defaultdict(set)
    for r in rows:
        current = periods.get(r.period_end)
        candidates = [d for d in (r.filed, current.filed if current else None) if d is not None]
        filed = max(candidates) if candidates else None
        start = r.period_start or (current.period_start if current else None)
        periods[r.period_end] = Period(r.period_end, start, r.fiscal_year, r.fiscal_quarter, filed)
        values[r.period_end][r.concept] = r.value
        if r.derived:
            derived[r.period_end].add(r.concept)
    return FinancialTable(
        periods=[periods[d] for d in sorted(periods)], values=dict(values), derived=dict(derived)
    )


@dataclass(frozen=True)
class StoredMetric:
    value: float | None
    na_reason: str | None


def load_metrics(
    session: Session, instrument_id: int, period_type: str
) -> dict[date, dict[str, StoredMetric]]:
    rows = session.scalars(
        select(FundamentalMetric)
        .where(
            FundamentalMetric.instrument_id == instrument_id,
            FundamentalMetric.period_type == period_type,
        )
        .order_by(FundamentalMetric.period_end)
    ).all()
    out: dict[date, dict[str, StoredMetric]] = defaultdict(dict)
    for r in rows:
        out[r.period_end][r.metric] = StoredMetric(r.value, r.na_reason)
    return dict(out)
