"""Comparación entre empresas: pares (pestaña Pares) y comparador libre (PLAN.md 1.10).

Cada fila sale del snapshot (`services.snapshot`), así que usa exactamente los mismos cálculos
que la ficha y la lista. Los pares no tienen que estar en la lista: sus datos se descargan
bajo demanda (`load_company`) y su snapshot queda guardado como caché.

- **Percentil:** posición de cada valor dentro del grupo (empresa + pares), ajustada a la
  dirección de la métrica: 100 = el mejor del grupo (el P/E más bajo, el margen más alto).
- **Mediana de los pares:** sin la propia empresa.
- **Puntaje por categoría:** promedio de los percentiles de la empresa en las métricas de esa
  categoría (valoración, rentabilidad, crecimiento y salud).
"""

import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from app.db.models import Instrument
from app.providers.registry import Providers
from app.services import company_data as cd
from app.services.peers import ensure_profile
from app.services.readers import load_prices
from app.services.snapshot import (
    SNAPSHOT_VERSION,
    compute_snapshot,
    latest_snapshots,
    load_context,
    store_snapshot,
)

# Un snapshot de un par con más días que esto se vuelve a calcular (con precios al día).
STALE_AFTER = timedelta(days=7)
MAX_COMPARE = 5


@dataclass(frozen=True)
class CompareMetric:
    key: str
    group: str
    higher_is_better: bool | None  # None: no se califica (tamaño, beta, dividend yield)


# (grupo, etiqueta del grupo, ¿entra al puntaje por categoría?)
GROUPS: list[tuple[str, str, bool]] = [
    ("contexto", "Tamaño, rendimiento y riesgo", False),
    ("valoracion", "Valoración", True),
    ("rentabilidad", "Rentabilidad", True),
    ("crecimiento", "Crecimiento", True),
    ("salud", "Salud financiera", True),
]

METRICS: list[CompareMetric] = [
    CompareMetric("market_cap", "contexto", None),
    CompareMetric("return_1y", "contexto", True),
    CompareMetric("return_3y", "contexto", True),
    CompareMetric("volatility", "contexto", False),
    CompareMetric("beta", "contexto", None),
    CompareMetric("max_drawdown_1y", "contexto", True),
    CompareMetric("pe", "valoracion", False),
    CompareMetric("ev_ebitda", "valoracion", False),
    CompareMetric("ps", "valoracion", False),
    CompareMetric("pb", "valoracion", False),
    CompareMetric("p_fcf", "valoracion", False),
    CompareMetric("fcf_yield", "valoracion", True),
    CompareMetric("dividend_yield", "valoracion", None),
    CompareMetric("gross_margin", "rentabilidad", True),
    CompareMetric("operating_margin", "rentabilidad", True),
    CompareMetric("net_margin", "rentabilidad", True),
    CompareMetric("fcf_margin", "rentabilidad", True),
    CompareMetric("roe", "rentabilidad", True),
    CompareMetric("roic", "rentabilidad", True),
    CompareMetric("revenue_growth", "crecimiento", True),
    CompareMetric("revenue_cagr_3y", "crecimiento", True),
    CompareMetric("revenue_cagr_5y", "crecimiento", True),
    CompareMetric("eps_growth", "crecimiento", True),
    CompareMetric("eps_diluted_cagr_3y", "crecimiento", True),
    CompareMetric("debt_to_equity", "salud", False),
    CompareMetric("net_debt_to_ebitda", "salud", False),
    CompareMetric("current_ratio", "salud", True),
    CompareMetric("interest_coverage", "salud", True),
    CompareMetric("piotroski", "salud", True),
    CompareMetric("altman_z", "salud", True),
    # Solo importa si pasa el umbral: un M más bajo no es "mejor" empresa.
    CompareMetric("beneish_m", "salud", None),
]
SCORED_GROUPS = [g for g, _, scored in GROUPS if scored]


@dataclass
class Row:
    ticker: str
    name: str | None
    type: str
    sector: str | None
    industry: str | None
    as_of: date | None
    values: dict[str, float | None]
    na: dict[str, str]
    percentiles: dict[str, float | None] = field(default_factory=dict)
    scores: dict[str, float | None] = field(default_factory=dict)


def row_from_snapshot(inst: Instrument, snap: dict[str, Any]) -> Row:
    values = snap.get("values", {})
    return Row(
        ticker=inst.symbol,
        name=inst.name,
        type=inst.type,
        sector=snap.get("sector"),
        industry=snap.get("industry"),
        as_of=date.fromisoformat(snap["as_of"]) if snap.get("as_of") else None,
        values={m.key: values.get(m.key) for m in METRICS},
        na={k: v for k, v in snap.get("na", {}).items() if k in {m.key for m in METRICS}},
    )


def percentile_rank(value: float, group: Sequence[float], higher_is_better: bool) -> float | None:
    """0–100: qué parte del resto del grupo queda peor (empates cuentan la mitad)."""
    others = list(group)
    others.remove(value)
    if not others:
        return None
    worse = sum(1 for v in others if (v < value if higher_is_better else v > value))
    ties = sum(1 for v in others if v == value)
    return 100 * (worse + ties / 2) / len(others)


def apply_stats(rows: list[Row]) -> None:
    """Percentiles por métrica y puntajes por categoría de cada fila (en el lugar)."""
    for metric in METRICS:
        values = [r.values[metric.key] for r in rows if r.values.get(metric.key) is not None]
        for row in rows:
            v = row.values.get(metric.key)
            row.percentiles[metric.key] = (
                percentile_rank(v, values, metric.higher_is_better)  # type: ignore[arg-type]
                if v is not None and metric.higher_is_better is not None
                else None
            )
    for row in rows:
        for group in SCORED_GROUPS:
            pcts = [
                p
                for m in METRICS
                if m.group == group and (p := row.percentiles.get(m.key)) is not None
            ]
            row.scores[group] = statistics.fmean(pcts) if len(pcts) >= 2 else None


def peer_median(rows: Iterable[Row]) -> dict[str, float | None]:
    rows = list(rows)
    out: dict[str, float | None] = {}
    for metric in METRICS:
        values = [v for r in rows if (v := r.values.get(metric.key)) is not None]
        out[metric.key] = statistics.median(values) if values else None
    return out


def _is_fresh(snap: dict[str, Any] | None, now: datetime) -> bool:
    if not snap or snap.get("version") != SNAPSHOT_VERSION or not snap.get("as_of"):
        return False
    return now.date() - date.fromisoformat(snap["as_of"]) <= STALE_AFTER


def cached_rows(
    session: Session, symbols: Sequence[str], now: datetime
) -> tuple[dict[str, Row], list[str]]:
    """Filas con snapshot vigente y los tickers que falta cargar (sin descargar nada)."""
    instruments = {s: cd.get_instrument(session, s) for s in symbols}
    snaps = latest_snapshots(session, [i.id for i in instruments.values() if i is not None])
    rows: dict[str, Row] = {}
    pending: list[str] = []
    for symbol, inst in instruments.items():
        snap = snaps.get(inst.id) if inst is not None else None
        if inst is not None and snap is not None and _is_fresh(snap, now):
            rows[symbol] = row_from_snapshot(inst, snap)
        else:
            pending.append(symbol)
    return rows, pending


def snapshot_row(session: Session, inst: Instrument) -> Row | None:
    """Recalcula y guarda el snapshot del instrumento con lo guardado."""
    data = compute_snapshot(session, inst, load_context(session))
    if data is None:
        return None
    store_snapshot(session, inst, data)
    session.commit()
    return row_from_snapshot(inst, data)


def load_company(
    session: Session, providers: Providers, symbol: str, now: datetime
) -> tuple[Row | None, list[str]]:
    """Descarga lo que falte de un ticker (precios, fundamentales, industria) y su snapshot."""
    inst = cd.ensure_instrument(session, providers, symbol, now)
    warnings = cd.ensure_prices(session, providers, inst, now)  # NoData si no hay precios
    warnings += cd.ensure_fundamentals(session, providers, inst, now).warnings
    warnings += ensure_profile(session, providers, inst, now)
    return snapshot_row(session, inst), warnings


# --- Rendimiento relativo ----------------------------------------------------------------

RANGES: dict[str, pd.DateOffset] = {
    "6M": pd.DateOffset(months=6),
    "1A": pd.DateOffset(years=1),
    "3A": pd.DateOffset(years=3),
    "5A": pd.DateOffset(years=5),
}


@dataclass(frozen=True)
class Performance:
    dates: list[date]
    series: dict[str, list[float | None]]
    missing: list[str]


def relative_performance(session: Session, symbols: Sequence[str], price_range: str) -> Performance:
    """Rendimiento total (precio ajustado por dividendos) en base 100 desde el inicio del rango.

    Solo con precios guardados. Desde 3 años se usan cierres semanales.
    """
    closes: dict[str, pd.Series] = {}
    missing = []
    for symbol in symbols:
        inst = cd.get_instrument(session, symbol)
        prices = load_prices(session, inst.id) if inst is not None else pd.DataFrame()
        if prices.empty:
            missing.append(symbol)
        else:
            closes[symbol] = prices["adj_close"]
    if not closes:
        return Performance([], {}, missing)
    frame = pd.DataFrame(closes).sort_index()
    end = frame.index[-1]
    frame = frame.loc[end - RANGES[price_range] :]
    if price_range in ("3A", "5A"):
        frame = frame.resample("W-FRI").last()
    frame = frame.ffill().dropna(how="all")
    series: dict[str, list[float | None]] = {}
    for symbol in closes:
        col = frame[symbol]
        valid = col.dropna()
        if valid.empty:
            missing.append(symbol)
            continue
        base = float(valid.iloc[0])
        series[symbol] = [None if pd.isna(v) else round(float(v / base * 100), 3) for v in col]
    return Performance([d.date() for d in frame.index], series, missing)
