"""Valor actual de cada ratio de la ficha (PLAN.md 1.6).

Una sola fuente para la pestaña Ratios y para el snapshot de la lista de interés:
- Múltiplos de valoración (y buyback/shareholder yield): al precio del día con el TTM vigente.
- Ratios que no dependen del precio: los guardados del último TTM o, si no hay, del último año.
"""

from datetime import date

import pandas as pd

from app.analytics.ratios import Metric, valuation_metrics
from app.api.labels import RATIO_GROUPS, VALUATION_KEYS
from app.services.readers import FinancialTable, StoredMetric

NA_ESTIMATES = "requiere estimados de analistas (fase 2)"
RATIO_KEYS = tuple(key for _, _, items in RATIO_GROUPS for key, _, _ in items)


def dps_ttm(dividends: pd.Series, as_of: pd.Timestamp) -> float:
    """Dividendos por acción pagados en los 12 meses que terminan en `as_of`."""
    window = dividends.loc[as_of - pd.DateOffset(years=1) + pd.Timedelta(days=1) : as_of]
    return float(window.sum())


def price_on(prices: pd.DataFrame, when: date) -> float | None:
    """Cierre (ajustado por splits) del día o del último día hábil anterior."""
    sliced = prices.loc[: pd.Timestamp(when), "close"]
    return None if sliced.empty else float(sliced.iloc[-1])


def current_ratios(
    *,
    price: float,
    dps: float,
    ttm: FinancialTable,
    metrics_ttm: dict[date, dict[str, StoredMetric]],
    metrics_fy: dict[date, dict[str, StoredMetric]],
    financial: bool,
) -> dict[str, Metric]:
    """Valor actual de cada ratio de `RATIO_GROUPS`, con su motivo si es N/A."""
    latest = ttm.latest()
    val = valuation_metrics(
        price=price,
        shares=latest.get("diluted_shares"),
        ttm=latest,
        balance=latest,
        dps_ttm=dps,
        financial_company=financial,
    )
    val["peg"] = Metric.na(NA_ESTIMATES) if val["pe"].ok else val["pe"]

    latest_ttm = ttm.periods[-1].period_end if ttm.periods else None
    current_fund = metrics_ttm.get(latest_ttm, {}) if latest_ttm else {}
    latest_fy = metrics_fy[max(metrics_fy)] if metrics_fy else {}

    out: dict[str, Metric] = {}
    for key in RATIO_KEYS:
        if key in VALUATION_KEYS:
            out[key] = val[key]
            continue
        stored = current_fund.get(key) or latest_fy.get(key)
        out[key] = Metric(stored.value, stored.na_reason) if stored else Metric.na("faltan datos")
    return out


def valuation_history(
    ttm: FinancialTable,
    prices: pd.DataFrame,
    dividends: pd.Series,
    financial: bool,
    since: date,
) -> dict[str, list[tuple[date, float | None]]]:
    """Múltiplos al cierre de cada trimestre: precio de ese día ÷ métrica TTM vigente."""
    out: dict[str, list[tuple[date, float | None]]] = {k: [] for k in VALUATION_KEYS}
    for p in ttm.periods:
        if p.period_end < since:
            continue
        price = price_on(prices, p.period_end)
        if price is None:
            continue
        values = ttm.at(p.period_end)
        val = valuation_metrics(
            price=price,
            shares=values.get("diluted_shares"),
            ttm=values,
            balance=values,
            dps_ttm=dps_ttm(dividends, pd.Timestamp(p.period_end)),
            financial_company=financial,
        )
        for key in VALUATION_KEYS:
            out[key].append((p.period_end, val[key].value))
    return out
