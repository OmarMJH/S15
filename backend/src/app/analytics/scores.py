"""Scores de calidad (PLAN.md 1.8): Piotroski F-Score y Altman Z / Z″.

Los valores llegan como `Values` (concepto → valor) de `concepts.yaml`: flujos del periodo y
saldos al cierre, igual que en `ratios.py`. Un criterio o componente que no se puede calcular
es `None`, con su motivo; nunca infinito ni error (PLAN.md 5.5).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from app.analytics.ratios import NA_FINANCIAL, Values, average, ratio

# --- Piotroski F-Score -------------------------------------------------------------------

# Con menos criterios evaluables que esto, el puntaje no es comparable y queda N/A.
MIN_EVALUATED = 7

PiotroskiGroup = Literal["rentabilidad", "apalancamiento", "eficiencia"]


@dataclass(frozen=True)
class Criterion:
    key: str
    label: str
    group: PiotroskiGroup
    passed: bool | None  # None: no se pudo evaluar
    current: float | None
    previous: float | None
    note: str | None = None


@dataclass(frozen=True)
class PiotroskiScore:
    score: int | None
    evaluated: int
    criteria: list[Criterion] = field(default_factory=list)
    na_reason: str | None = None


def _get(values: Values | None, key: str) -> float | None:
    return None if values is None else values.get(key)


def _gross_margin(values: Values | None) -> float | None:
    if values is None:
        return None
    revenue = values.get("revenue")
    gross = values.get("gross_profit")
    if gross is None:
        cogs = values.get("cost_of_revenue")
        gross = None if revenue is None or cogs is None else revenue - cogs
    return ratio(gross, revenue, positive_den="ingresos ≤ 0").value


def _on_opening_assets(num: str, cur: Values | None, opening: Values | None) -> float | None:
    """`num` del año entre el activo total al inicio del año (cierre del anterior)."""
    return ratio(_get(cur, num), _get(opening, "total_assets"), positive_den="activo ≤ 0").value


def _leverage(cur: Values | None, prev: Values | None) -> float | None:
    """Deuda de largo plazo / activo promedio. Sin deuda de largo plazo reportada, 0."""
    if cur is None:
        return None
    assets = average(_get(prev, "total_assets"), cur.get("total_assets"))
    return ratio(cur.get("long_term_debt") or 0.0, assets, positive_den="activo ≤ 0").value


def _current_ratio(values: Values | None) -> float | None:
    return ratio(_get(values, "current_assets"), _get(values, "current_liabilities")).value


def _criterion(
    key: str,
    label: str,
    group: PiotroskiGroup,
    current: float | None,
    previous: float | None,
    passed: Callable[[float, float], bool],
) -> Criterion:
    """Compara el año contra el anterior; sin alguno de los dos, no se puede evaluar."""
    if current is None or previous is None:
        return Criterion(key, label, group, None, current, previous, "faltan datos")
    return Criterion(key, label, group, passed(current, previous), current, previous)


def _positive(key: str, label: str, current: float | None, previous: float | None) -> Criterion:
    """Criterio "mayor que cero"; el valor del año anterior solo se muestra como referencia."""
    if current is None:
        return Criterion(key, label, "rentabilidad", None, None, previous, "faltan datos")
    return Criterion(key, label, "rentabilidad", current > 0, current, previous)


def _tolerance(p: float) -> float:
    """Diferencias menores son ruido de punto flotante: dos años iguales no "mejoran"."""
    return 1e-9 * max(1.0, abs(p))


def _greater(c: float, p: float) -> bool:
    return c > p + _tolerance(p)


def _less_or_no_debt(c: float, p: float) -> bool:
    # Sin deuda de largo plazo en ninguno de los dos años no hubo deterioro: cuenta.
    return c < p - _tolerance(p) or (c == 0 and p == 0)


def _not_more(c: float, p: float) -> bool:
    return c <= p + _tolerance(p)


def piotroski(
    cur: Values,
    prev: Values | None,
    prev2: Values | None,
    *,
    financial_company: bool = False,
) -> PiotroskiScore:
    """F-Score del año `cur` contra el anterior (`prev`); `prev2` da el activo inicial de
    `prev`. Cada criterio cumplido suma 1 punto (0–9)."""
    if financial_company:
        return PiotroskiScore(None, 0, na_reason=NA_FINANCIAL)

    roa = _on_opening_assets("net_income", cur, prev)
    roa_prev = _on_opening_assets("net_income", prev, prev2)
    cfo = cur.get("operating_cash_flow")
    criteria = [
        _positive("roa_positive", "ROA > 0", roa, roa_prev),
        _positive("cfo_positive", "Flujo operativo > 0", cfo, _get(prev, "operating_cash_flow")),
        _criterion(
            "roa_improved", "ROA mayor que el año anterior", "rentabilidad", roa, roa_prev, _greater
        ),
        _criterion(
            "accruals",
            "Flujo operativo > utilidad neta",
            "rentabilidad",
            cfo,
            cur.get("net_income"),
            _greater,
        ),
        _criterion(
            "leverage_down",
            "Deuda LP / activo promedio menor",
            "apalancamiento",
            _leverage(cur, prev),
            _leverage(prev, prev2),
            _less_or_no_debt,
        ),
        _criterion(
            "current_ratio_up",
            "Razón circulante mayor",
            "apalancamiento",
            _current_ratio(cur),
            _current_ratio(prev),
            _greater,
        ),
        _criterion(
            "no_dilution",
            "Sin emisión neta de acciones",
            "apalancamiento",
            cur.get("diluted_shares"),
            _get(prev, "diluted_shares"),
            _not_more,
        ),
        _criterion(
            "gross_margin_up",
            "Margen bruto mayor",
            "eficiencia",
            _gross_margin(cur),
            _gross_margin(prev),
            _greater,
        ),
        _criterion(
            "asset_turnover_up",
            "Rotación de activos mayor",
            "eficiencia",
            _on_opening_assets("revenue", cur, prev),
            _on_opening_assets("revenue", prev, prev2),
            _greater,
        ),
    ]
    evaluated = sum(c.passed is not None for c in criteria)
    if evaluated < MIN_EVALUATED:
        missing = ", ".join(c.label for c in criteria if c.passed is None)
        return PiotroskiScore(None, evaluated, criteria, f"faltan datos: {missing}")
    return PiotroskiScore(sum(bool(c.passed) for c in criteria), evaluated, criteria)


# --- Altman Z ----------------------------------------------------------------------------

Zone = Literal["segura", "gris", "peligro"]
Model = Literal["Z", "Z''"]

# (coeficientes por componente, límite de la zona segura, límite de la zona de peligro)
MODELS: dict[Model, tuple[dict[str, float], float, float]] = {
    "Z": ({"x1": 1.2, "x2": 1.4, "x3": 3.3, "x4": 0.6, "x5": 1.0}, 2.99, 1.81),
    "Z''": ({"x1": 6.56, "x2": 3.26, "x3": 6.72, "x4": 1.05}, 2.6, 1.1),
}


@dataclass(frozen=True)
class AltmanScore:
    model: Model
    value: float | None
    zone: Zone | None
    components: dict[str, float | None]
    na_reason: str | None = None


def is_manufacturer(sic: str | None) -> bool:
    """Manufactura (SIC 2000–3999): usa la Z original; el resto, la Z″."""
    return sic is not None and sic.isdigit() and 2000 <= int(sic) <= 3999


def zone_for(model: Model, value: float) -> Zone:
    _, safe, distress = MODELS[model]
    if value > safe:
        return "segura"
    if value < distress:
        return "peligro"
    return "gris"


def _ebit(values: Values) -> float | None:
    """EBIT reportado o, si falta, utilidad antes de impuestos + intereses (como en XOM)."""
    ebit = values.get("operating_income")
    if ebit is not None:
        return ebit
    pretax, interest = values.get("pretax_income"), values.get("interest_expense")
    return None if pretax is None or interest is None else pretax + interest


def _liabilities(values: Values) -> float | None:
    total = values.get("total_liabilities")
    if total is not None:
        return total
    assets, equity = values.get("total_assets"), values.get("equity")
    if assets is None or equity is None:
        return None
    return assets - equity - (values.get("minority_interest") or 0.0)


def altman_z(
    values: Values,
    *,
    market_cap: float | None,
    manufacturer: bool,
    financial_company: bool = False,
) -> AltmanScore:
    """Z original (manufactura, con el valor de mercado del capital) o Z″ (capital en libros).

    `values`: flujos de 12 meses (EBIT, ventas) y saldos al cierre del mismo periodo.
    """
    model: Model = "Z" if manufacturer else "Z''"
    weights, _, _ = MODELS[model]
    if financial_company:
        return AltmanScore(model, None, None, {}, NA_FINANCIAL)
    assets = values.get("total_assets")
    if assets is None or assets <= 0:
        return AltmanScore(model, None, None, {}, "falta el activo total")

    ca, cl = values.get("current_assets"), values.get("current_liabilities")
    liabilities = _liabilities(values)
    equity = market_cap if model == "Z" else values.get("equity")
    components: dict[str, float | None] = {
        "x1": None if ca is None or cl is None else (ca - cl) / assets,
        "x2": ratio(values.get("retained_earnings"), assets).value,
        "x3": ratio(_ebit(values), assets).value,
        "x4": ratio(equity, liabilities, positive_den="pasivo total ≤ 0").value,
    }
    if model == "Z":
        components["x5"] = ratio(values.get("revenue"), assets).value
    missing = [k.upper() for k, v in components.items() if v is None]
    if missing:
        return AltmanScore(model, None, None, components, f"faltan datos para {', '.join(missing)}")
    value = sum(weights[k] * v for k, v in components.items() if v is not None)
    return AltmanScore(model, value, zone_for(model, value), components)
