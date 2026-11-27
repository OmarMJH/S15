"""Valoración intrínseca (PLAN.md 1.9): DCF, DCF inverso, múltiplos históricos, Graham y DDM.

Tasas y crecimientos van en fracción (0.08 = 8 %). Los valores por acción usan acciones
diluidas. Un resultado que no se puede calcular es N/A con su motivo (PLAN.md 5.5).
"""

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.analytics.ratios import Metric

# Límites de la búsqueda del DCF inverso: crecimiento de la etapa 1 entre −50 % y +100 % anual.
IMPLIED_LOW, IMPLIED_HIGH = -0.5, 1.0


@dataclass(frozen=True)
class DcfAssumptions:
    fcf_base: float  # FCF del año 0
    growth_high: float  # crecimiento anual de la etapa 1
    years_high: int  # años de la etapa 1
    years_fade: int  # años en que el crecimiento converge linealmente al terminal
    terminal_growth: float  # g de Gordon
    wacc: float
    net_debt: float  # deuda total − efectivo e inversiones de corto plazo
    shares: float  # acciones diluidas


@dataclass(frozen=True)
class ProjectionYear:
    year: int
    growth: float
    fcf: float
    discount_factor: float
    present_value: float


@dataclass(frozen=True)
class DcfResult:
    projection: list[ProjectionYear]
    terminal_value: float
    pv_terminal: float
    enterprise_value: float
    equity_value: float
    per_share: float

    @property
    def terminal_share(self) -> float:
        """Parte del EV que viene del valor terminal."""
        return self.pv_terminal / self.enterprise_value if self.enterprise_value else math.nan


def capm(risk_free: float, beta: float, equity_risk_premium: float) -> float:
    """Costo del capital: `Ke = R_f + β × prima de riesgo de mercado`."""
    return risk_free + beta * equity_risk_premium


def wacc(
    *,
    equity: float,
    debt: float,
    cost_of_equity: float,
    cost_of_debt: float,
    tax_rate: float,
) -> float:
    """`WACC = E/(D+E) · Ke + D/(D+E) · Kd · (1 − t)`, con E a valor de mercado."""
    total = equity + debt
    if total <= 0:
        return cost_of_equity
    return equity / total * cost_of_equity + debt / total * cost_of_debt * (1 - tax_rate)


def growth_path(a: DcfAssumptions) -> list[float]:
    """Crecimiento de cada año: etapa 1 fija y luego convergencia lineal al terminal.

    Con 5 + 5 años, el año 10 ya crece al terminal, que es el que sigue en el valor terminal.
    """
    path = [a.growth_high] * a.years_high
    for k in range(1, a.years_fade + 1):
        path.append(a.growth_high + (a.terminal_growth - a.growth_high) * k / a.years_fade)
    return path


def dcf_check(a: DcfAssumptions) -> str | None:
    """Motivo por el que el DCF no aplica con estos supuestos, o `None`."""
    if a.fcf_base <= 0:
        return "FCF base ≤ 0: el DCF no aplica"
    if a.shares <= 0:
        return "faltan las acciones diluidas"
    if a.wacc <= a.terminal_growth:
        return "el WACC debe ser mayor que el crecimiento terminal"
    if a.years_high + a.years_fade < 1:
        return "la proyección necesita al menos un año"
    return None


def dcf(a: DcfAssumptions) -> DcfResult:
    """DCF de flujo libre a la firma (PLAN.md 1.9). Requiere `dcf_check(a) is None`."""
    reason = dcf_check(a)
    if reason:
        raise ValueError(reason)
    projection: list[ProjectionYear] = []
    fcf = a.fcf_base
    for year, g in enumerate(growth_path(a), start=1):
        fcf *= 1 + g
        factor = 1 / (1 + a.wacc) ** year
        projection.append(ProjectionYear(year, g, fcf, factor, fcf * factor))
    n = len(projection)
    terminal = projection[-1].fcf * (1 + a.terminal_growth) / (a.wacc - a.terminal_growth)
    pv_terminal = terminal / (1 + a.wacc) ** n
    ev = sum(p.present_value for p in projection) + pv_terminal
    equity = ev - a.net_debt
    return DcfResult(projection, terminal, pv_terminal, ev, equity, equity / a.shares)


def dcf_per_share(a: DcfAssumptions) -> float | None:
    return None if dcf_check(a) else dcf(a).per_share


def sensitivity(
    a: DcfAssumptions, waccs: Sequence[float], growths: Sequence[float]
) -> list[list[float | None]]:
    """Valor por acción para cada WACC (filas) y crecimiento terminal (columnas)."""
    return [[dcf_per_share(replace(a, wacc=w, terminal_growth=g)) for g in growths] for w in waccs]


def implied_growth(a: DcfAssumptions, price: float, *, tolerance: float = 1e-7) -> Metric:
    """DCF inverso: crecimiento de la etapa 1 con el que el DCF da el precio actual."""
    reason = dcf_check(a)
    if reason:
        return Metric.na(reason)
    if price <= 0:
        return Metric.na("precio ≤ 0")

    def value(g: float) -> float:
        return dcf(replace(a, growth_high=g)).per_share

    lo, hi = IMPLIED_LOW, IMPLIED_HIGH
    if value(lo) > price:
        return Metric.na("el precio implica un crecimiento menor a −50 % anual")
    if value(hi) < price:
        return Metric.na("el precio implica un crecimiento mayor a 100 % anual")
    while hi - lo > tolerance:
        mid = (lo + hi) / 2
        if value(mid) < price:
            lo = mid
        else:
            hi = mid
    return Metric((lo + hi) / 2)


# --- Métodos complementarios -------------------------------------------------------------


def graham_number(eps: float | None, bvps: float | None) -> Metric:
    """`√(22.5 × EPS × valor en libros por acción)`; N/A si alguno es ≤ 0."""
    if eps is None or bvps is None:
        return Metric.na("faltan datos")
    if eps <= 0:
        return Metric.na("EPS ≤ 0")
    if bvps <= 0:
        return Metric.na("valor en libros ≤ 0")
    return Metric(math.sqrt(22.5 * eps * bvps))


def ddm(dps: float | None, growth: float, cost_of_equity: float) -> Metric:
    """Gordon: `P = D₁ / (Ke − g)`, con `D₁ = DPS × (1 + g)`."""
    if dps is None or dps <= 0:
        return Metric.na("no paga dividendos")
    if cost_of_equity <= growth:
        return Metric.na("el costo del capital debe ser mayor que g")
    return Metric(dps * (1 + growth) / (cost_of_equity - growth))


@dataclass(frozen=True)
class MultipleStats:
    count: int
    mean: float | None
    median: float | None
    p25: float | None
    p75: float | None


def multiple_stats(history: Sequence[float | None], *, min_points: int = 4) -> MultipleStats:
    """Media, mediana y cuartiles de una serie de múltiplos; ignora los N/A."""
    values = sorted(v for v in history if v is not None and math.isfinite(v))
    if len(values) < min_points:
        return MultipleStats(len(values), None, None, None, None)
    q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return MultipleStats(len(values), statistics.fmean(values), statistics.median(values), q1, q3)


def implied_price(
    key: str,
    multiple: float | None,
    *,
    eps: float | None,
    fcf: float | None,
    ebitda: float | None,
    net_debt: float | None,
    shares: float | None,
) -> float | None:
    """Precio por acción si el múltiplo volviera a `multiple` con las métricas TTM actuales."""
    if multiple is None or shares is None or shares <= 0:
        return None
    match key:
        case "pe":
            return None if eps is None or eps <= 0 else multiple * eps
        case "p_fcf":
            return None if fcf is None or fcf <= 0 else multiple * fcf / shares
        case "ev_ebitda":
            if ebitda is None or ebitda <= 0 or net_debt is None:
                return None
            return (multiple * ebitda - net_debt) / shares
    return None
