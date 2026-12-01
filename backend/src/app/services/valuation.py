"""Valoración de una empresa con sus datos guardados (PLAN.md 1.9 y 2.5).

- `load_valuation_data`: lo que no depende de los supuestos (precio, TTM, balance, historia).
- `default_assumptions`: supuestos precargados con su origen (cada uno es editable en la app).
- `evaluate`: DCF, sensibilidad, DCF inverso y DDM con unos supuestos dados.

Las fórmulas viven en `app.analytics.valuation`; aquí solo se juntan los datos.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

import pandas as pd

from app.analytics import risk, technical
from app.analytics.ratios import Metric, derived, effective_tax_rate
from app.analytics.valuation import (
    DcfAssumptions,
    DcfResult,
    MultipleStats,
    capm,
    dcf,
    dcf_check,
    ddm,
    graham_number,
    implied_growth,
    implied_price,
    multiple_stats,
    sensitivity,
    wacc,
)
from app.services.ratios import dps_ttm, valuation_history
from app.services.readers import FinancialTable, StoredMetric

DEFAULT_RISK_FREE = 0.04
DEFAULT_ERP = 0.05
DEFAULT_TERMINAL = 0.025
DEFAULT_YEARS_HIGH = 5
DEFAULT_YEARS_FADE = 5
DEFAULT_TAX = 0.21
DEFAULT_GROWTH = 0.05
DEFAULT_DDM_GROWTH = 0.03
GROWTH_CAP = (0.0, 0.15)
DDM_GROWTH_CAP = (0.0, 0.05)
KD_SPREAD = 0.01  # sin gasto por intereses: Kd = R_f + 1 %
TAX_CAP = (0.0, 0.5)
# Sensibilidad: WACC ± 2 puntos y g ± 1 punto, en pasos de 1 y 0.5 puntos.
WACC_STEPS = (-0.02, -0.01, 0.0, 0.01, 0.02)
GROWTH_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)
MULTIPLES = (("pe", "P/E"), ("ev_ebitda", "EV/EBITDA"), ("p_fcf", "P/FCF"))
NA_FINANCIAL_DCF = "no aplica a financieras: su flujo libre no mide la caja del negocio"

FcfBase = Literal["ttm", "avg3"]


def blume(beta: float) -> float:
    """Beta ajustada de Blume: `2/3 × β + 1/3` (la que usan Bloomberg y Value Line)."""
    return 2 / 3 * beta + 1 / 3


def _clamp(value: float, bounds: tuple[float, float]) -> float:
    return min(max(value, bounds[0]), bounds[1])


@dataclass(frozen=True)
class MultipleRow:
    key: str
    label: str
    current: float | None
    stats_5y: MultipleStats
    stats_10y: MultipleStats
    implied_median: float | None  # precio si volviera a la mediana (10 años, o 5 si no hay)
    implied_p25: float | None
    implied_p75: float | None


@dataclass
class ValuationData:
    price: float
    price_date: date
    period_end: date | None
    financial: bool
    shares: float | None
    net_debt: float | None
    total_debt: float
    market_cap: float | None
    eps: float | None
    bvps: float | None
    ebitda: float | None
    fcf_ttm: float | None
    fcf_avg3: float | None
    dps: float
    interest: float | None
    debt_year_ago: float | None
    income_tax: float | None
    pretax_income: float | None
    revenue_cagr_5y: float | None
    revenue_cagr_3y: float | None
    dps_cagr_5y: float | None
    fcf_history: list[tuple[int, date, float | None]]
    multiples: list[MultipleRow] = field(default_factory=list)
    range_52w: tuple[float | None, float | None] = (None, None)


def load_valuation_data(
    *,
    prices: pd.DataFrame,
    dividends: pd.Series,
    ttm: FinancialTable,
    fy: FinancialTable,
    metrics_fy: dict[date, dict[str, StoredMetric]],
    financial: bool,
) -> ValuationData:
    """Datos de la valoración a partir de lo guardado (precios, TTM y años fiscales)."""
    last_ts = prices.index[-1]
    price = float(prices["close"].iloc[-1])
    latest = ttm.latest()
    shares = latest.get("diluted_shares")
    total_debt = derived(latest, "total_debt") or 0.0
    cash = derived(latest, "cash_and_sti")
    net_debt = None if cash is None else total_debt - cash
    equity = latest.get("equity")

    # Deuda de hace un año (mismo trimestre) para el costo de la deuda promedio.
    debt_year_ago = None
    if len(ttm.periods) >= 5:
        debt_year_ago = derived(ttm.at(ttm.periods[-5].period_end), "total_debt")

    fcf_history = [
        (p.fiscal_year, p.period_end, derived(fy.at(p.period_end), "fcf")) for p in fy.periods
    ]
    last3 = [v for _, _, v in fcf_history[-3:] if v is not None]
    latest_fy = metrics_fy[max(metrics_fy)] if metrics_fy else {}

    def stored(key: str) -> float | None:
        m = latest_fy.get(key)
        return m.value if m else None

    r52 = technical.range_52w(
        prices["high"].fillna(prices["close"]),
        prices["low"].fillna(prices["close"]),
        prices["close"],
    )
    data = ValuationData(
        price=price,
        price_date=last_ts.date(),
        period_end=ttm.periods[-1].period_end if ttm.periods else None,
        financial=financial,
        shares=shares,
        net_debt=net_debt,
        total_debt=total_debt,
        market_cap=price * shares if shares else None,
        eps=latest.get("eps_diluted"),
        bvps=equity / shares if equity is not None and shares else None,
        ebitda=derived(latest, "ebitda"),
        fcf_ttm=derived(latest, "fcf"),
        fcf_avg3=sum(last3) / len(last3) if len(last3) == 3 else None,
        dps=dps_ttm(dividends, last_ts),
        interest=latest.get("interest_expense"),
        debt_year_ago=debt_year_ago,
        income_tax=latest.get("income_tax"),
        pretax_income=latest.get("pretax_income"),
        revenue_cagr_5y=stored("revenue_cagr_5y"),
        revenue_cagr_3y=stored("revenue_cagr_3y"),
        dps_cagr_5y=stored("dividends_per_share_cagr_5y"),
        fcf_history=fcf_history,
        range_52w=(r52.low, r52.high),
    )
    data.multiples = _multiples(data, ttm, prices, dividends)
    return data


def _multiples(
    data: ValuationData, ttm: FinancialTable, prices: pd.DataFrame, dividends: pd.Series
) -> list[MultipleRow]:
    end = data.period_end or data.price_date
    history = valuation_history(
        ttm, prices, dividends, data.financial, end - timedelta(days=round(365.25 * 10))
    )
    five_years = end - timedelta(days=round(365.25 * 5))
    kwargs = {
        "eps": data.eps,
        "fcf": data.fcf_ttm,
        "ebitda": data.ebitda,
        "net_debt": data.net_debt,
        "shares": data.shares,
    }
    current = {
        "pe": data.price / data.eps if data.eps and data.eps > 0 else None,
        "p_fcf": (
            data.market_cap / data.fcf_ttm
            if data.market_cap and data.fcf_ttm and data.fcf_ttm > 0
            else None
        ),
        "ev_ebitda": (
            (data.market_cap + data.net_debt) / data.ebitda
            if not data.financial
            and data.market_cap is not None
            and data.net_debt is not None
            and data.ebitda
            and data.ebitda > 0
            else None
        ),
    }
    rows = []
    for key, label in MULTIPLES:
        points = history.get(key, [])
        s10 = multiple_stats([v for _, v in points])
        s5 = multiple_stats([v for d, v in points if d >= five_years])
        ref = s10 if s10.median is not None else s5
        rows.append(
            MultipleRow(
                key=key,
                label=label,
                current=current[key],
                stats_5y=s5,
                stats_10y=s10,
                implied_median=implied_price(key, ref.median, **kwargs),
                implied_p25=implied_price(key, ref.p25, **kwargs),
                implied_p75=implied_price(key, ref.p75, **kwargs),
            )
        )
    return rows


# --- Comparables (2.5) -------------------------------------------------------------------

MIN_PEERS = 3


@dataclass(frozen=True)
class ComparableRow:
    key: str
    label: str
    current: float | None
    peers: int
    median: float | None
    p25: float | None
    p75: float | None
    implied_median: float | None  # precio si cotizara a la mediana de sus pares
    implied_p25: float | None
    implied_p75: float | None


def comparables(
    data: ValuationData, peer_values: Sequence[Mapping[str, float | None]]
) -> list[ComparableRow]:
    """Precio implícito con los múltiplos actuales de los pares (mediana y cuartiles).

    Solo cuentan los múltiplos positivos (un P/E negativo no dice cuánto vale la empresa) y
    hacen falta al menos 3 pares con dato. EV/EBITDA no aplica a financieras.
    """
    kwargs = {
        "eps": data.eps,
        "fcf": data.fcf_ttm,
        "ebitda": data.ebitda,
        "net_debt": data.net_debt,
        "shares": data.shares,
    }
    current = {m.key: m.current for m in data.multiples}
    rows = []
    for key, label in MULTIPLES:
        values = [
            v
            for peer in peer_values
            if (v := peer.get(key)) is not None and v > 0 and math.isfinite(v)
        ]
        if data.financial and key == "ev_ebitda":
            values = []
        stats = multiple_stats(values, min_points=MIN_PEERS)
        rows.append(
            ComparableRow(
                key=key,
                label=label,
                current=current.get(key),
                peers=len(values),
                median=stats.median,
                p25=stats.p25,
                p75=stats.p75,
                implied_median=implied_price(key, stats.median, **kwargs),
                implied_p25=implied_price(key, stats.p25, **kwargs),
                implied_p75=implied_price(key, stats.p75, **kwargs),
            )
        )
    return rows


# --- Supuestos ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Assumptions:
    fcf_base_kind: FcfBase
    growth_high: float
    years_high: int
    years_fade: int
    terminal_growth: float
    risk_free: float
    beta: float
    equity_risk_premium: float
    cost_of_debt: float
    tax_rate: float
    ddm_growth: float
    wacc_override: float | None = None


def default_assumptions(
    data: ValuationData,
    *,
    risk_free: float | None,
    risk_free_date: date | None,
    beta: float | None,
) -> tuple[Assumptions, dict[str, str]]:
    """Supuestos precargados y, para cada uno, de dónde salió."""
    notes: dict[str, str] = {}
    if risk_free is None:
        rf = DEFAULT_RISK_FREE
        notes["risk_free"] = (
            "Sin la serie DGS10 de FRED (falta FRED_API_KEY): se usa 4.0 % como referencia."
        )
    else:
        rf = risk_free
        notes["risk_free"] = f"Treasury a 10 años (FRED DGS10) al {risk_free_date}."
    if beta is None:
        b = 1.0
        notes["beta"] = "Sin historia suficiente para la beta: se usa 1.0."
    else:
        # Las betas tienden a 1 con el tiempo: para el costo del capital se usa la ajustada.
        b = blume(beta)
        notes["beta"] = (
            f"Beta de 5 años semanal contra SPY ({beta:.2f}), ajustada hacia 1 "
            "(Blume: 2/3 β + 1/3)."
        )

    cagrs = [
        (years, v)
        for years, v in ((3, data.revenue_cagr_3y), (5, data.revenue_cagr_5y))
        if v is not None
    ]
    if not cagrs:
        notes["growth_high"] = "Sin CAGR de ingresos: se usa 5 %."
        g = DEFAULT_GROWTH
    else:
        # Promediar 3 y 5 años amortigua el efecto base (ej. partir del mínimo de 2020).
        g = _clamp(sum(v for _, v in cagrs) / len(cagrs), GROWTH_CAP)
        detail = ", ".join(f"{years} años {v:.1%}" for years, v in cagrs)
        notes["growth_high"] = f"Promedio del CAGR de ingresos ({detail}), acotado a 0–15 %."

    debt_avg = (
        (data.total_debt + data.debt_year_ago) / 2
        if data.debt_year_ago is not None
        else data.total_debt
    )
    if data.interest and data.interest > 0 and debt_avg > 0:
        kd = _clamp(data.interest / debt_avg, (0.0, 0.2))
        notes["cost_of_debt"] = "Gasto por intereses TTM / deuda promedio del último año."
    else:
        kd = rf + KD_SPREAD
        notes["cost_of_debt"] = "Sin gasto por intereses o sin deuda: R_f + 1 %."

    tax = effective_tax_rate(data.income_tax, data.pretax_income)
    if tax.value is None:
        t = DEFAULT_TAX
        notes["tax_rate"] = "Sin tasa efectiva: se usa la federal de EUA (21 %)."
    else:
        t = _clamp(tax.value, TAX_CAP)
        notes["tax_rate"] = "Tasa efectiva TTM: impuestos / utilidad antes de impuestos."

    ke = capm(rf, b, DEFAULT_ERP)
    if data.dps_cagr_5y is None:
        ddm_g = DEFAULT_DDM_GROWTH
        ddm_note = "Sin historia de dividendos de 5 años: 3 %"
    else:
        ddm_g = _clamp(data.dps_cagr_5y, DDM_GROWTH_CAP)
        ddm_note = (
            f"CAGR del dividendo por acción de 5 años ({data.dps_cagr_5y:.1%}), acotado a 0–5 %"
        )
    # Gordon necesita Ke > g: se deja al menos un punto de diferencia.
    if ddm_g > ke - 0.01:
        ddm_g = ke - 0.01
        ddm_note += f"; limitado a Ke − 1 punto ({ddm_g:.1%})"
    notes["ddm_growth"] = ddm_note + "."
    notes["equity_risk_premium"] = (
        "Prima de riesgo de mercado de referencia (Damodaran: 4.5–5.5 %)."
    )
    notes["fcf_base"] = "FCF de los últimos 12 meses (flujo operativo − CapEx)."

    return (
        Assumptions(
            fcf_base_kind="ttm",
            growth_high=g,
            years_high=DEFAULT_YEARS_HIGH,
            years_fade=DEFAULT_YEARS_FADE,
            terminal_growth=DEFAULT_TERMINAL,
            risk_free=rf,
            beta=b,
            equity_risk_premium=DEFAULT_ERP,
            cost_of_debt=kd,
            tax_rate=t,
            ddm_growth=ddm_g,
        ),
        notes,
    )


# --- Evaluación --------------------------------------------------------------------------


@dataclass(frozen=True)
class Evaluation:
    fcf_base: float | None
    cost_of_equity: float
    wacc: float
    equity_weight: float
    result: DcfResult | None
    na_reason: str | None
    implied_growth: Metric
    waccs: list[float]
    growths: list[float]
    grid: list[list[float | None]]
    ddm: Metric
    ddm_range: tuple[float, float] | None
    dcf_range: tuple[float, float] | None

    @property
    def per_share(self) -> float | None:
        return self.result.per_share if self.result else None


def _range(values: list[float | None]) -> tuple[float, float] | None:
    clean = [v for v in values if v is not None and math.isfinite(v)]
    return (min(clean), max(clean)) if clean else None


def evaluate(data: ValuationData, a: Assumptions) -> Evaluation:
    fcf_base = data.fcf_ttm if a.fcf_base_kind == "ttm" else data.fcf_avg3
    ke = capm(a.risk_free, a.beta, a.equity_risk_premium)
    equity = data.market_cap or 0.0
    rate = a.wacc_override
    if rate is None:
        rate = wacc(
            equity=equity,
            debt=data.total_debt,
            cost_of_equity=ke,
            cost_of_debt=a.cost_of_debt,
            tax_rate=a.tax_rate,
        )
    total = equity + data.total_debt
    weight = equity / total if total > 0 else 1.0

    base = DcfAssumptions(
        fcf_base=fcf_base if fcf_base is not None else math.nan,
        growth_high=a.growth_high,
        years_high=a.years_high,
        years_fade=a.years_fade,
        terminal_growth=a.terminal_growth,
        wacc=rate,
        net_debt=data.net_debt if data.net_debt is not None else math.nan,
        shares=data.shares or 0.0,
    )
    if data.financial:
        reason: str | None = NA_FINANCIAL_DCF
    elif fcf_base is None:
        reason = "falta el FCF" + (" de 3 años" if a.fcf_base_kind == "avg3" else "")
    elif data.net_debt is None:
        reason = "falta el efectivo para la deuda neta"
    else:
        reason = dcf_check(base)
    result = dcf(base) if reason is None else None

    waccs = [rate + s for s in WACC_STEPS]
    growths = [a.terminal_growth + s for s in GROWTH_STEPS]
    grid = sensitivity(base, waccs, growths) if reason is None else []
    dcf_range = _range([grid[r][c] for r in (1, 2, 3) for c in (1, 2, 3)]) if grid else None
    implied = implied_growth(base, data.price) if reason is None else Metric.na(reason)

    ddm_value = ddm(data.dps, a.ddm_growth, ke)
    ddm_range = (
        _range([ddm(data.dps, a.ddm_growth + s, ke).value for s in (-0.005, 0.0, 0.005)])
        if ddm_value.ok
        else None
    )
    return Evaluation(
        fcf_base=fcf_base,
        cost_of_equity=ke,
        wacc=rate,
        equity_weight=weight,
        result=result,
        na_reason=reason,
        implied_growth=implied,
        waccs=waccs,
        growths=growths,
        grid=grid,
        ddm=ddm_value,
        ddm_range=ddm_range,
        dcf_range=dcf_range,
    )


def graham(data: ValuationData) -> Metric:
    return graham_number(data.eps, data.bvps)


def risk_inputs(prices: pd.DataFrame, bench: pd.DataFrame) -> float | None:
    """Beta de 5 años semanal contra el benchmark; con poca historia, 1 año diario."""
    if bench.empty:
        return None
    adj, b_adj = prices["adj_close"], bench["adj_close"]
    beta = risk.beta(adj, b_adj)
    if beta is None:
        beta = risk.beta(adj, b_adj, years=1, freq="D", min_observations=120)
    return beta
