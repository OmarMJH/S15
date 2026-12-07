"""Scores de calidad (PLAN.md 1.8): Piotroski F-Score, Altman Z / Z″ y Beneish M-Score.

Los valores llegan como `Values` (concepto → valor) de `concepts.yaml`: flujos del periodo y
saldos al cierre, igual que en `ratios.py`. Un criterio o componente que no se puede calcular
es `None`, con su motivo; nunca infinito ni error (PLAN.md 5.5).
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from app.analytics.ratios import NA_FINANCIAL, Values, average, derived, ratio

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
        "x3": ratio(derived(values, "ebit"), assets).value,
        "x4": ratio(equity, liabilities, positive_den="pasivo total ≤ 0").value,
    }
    if model == "Z":
        components["x5"] = ratio(values.get("revenue"), assets).value
    missing = [k.upper() for k, v in components.items() if v is None]
    if missing:
        return AltmanScore(model, None, None, components, f"faltan datos para {', '.join(missing)}")
    value = sum(weights[k] * v for k, v in components.items() if v is not None)
    return AltmanScore(model, value, zone_for(model, value), components)


# --- Beneish M-Score ---------------------------------------------------------------------

# Modelo de 8 variables de Beneish (1999), "The Detection of Earnings Manipulation".
BENEISH_INTERCEPT = -4.84
BENEISH_WEIGHTS: dict[str, float] = {
    "dsri": 0.920,
    "gmi": 0.528,
    "aqi": 0.404,
    "sgi": 0.892,
    "depi": 0.115,
    "sgai": -0.172,
    "lvgi": -0.327,
    "tata": 4.679,
}
# Arriba de este valor el modelo marca a la empresa como posible manipuladora.
BENEISH_THRESHOLD = -1.78
# Un índice sin datos se toma como 1 (sin cambio contra el año anterior), hasta este número;
# con más, el M-Score queda N/A. SGI y TATA no admiten sustituto.
BENEISH_MAX_NEUTRAL = 2
BENEISH_REQUIRED = frozenset({"sgi", "tata"})


@dataclass(frozen=True)
class BeneishIndex:
    key: str
    value: float | None  # el que entra al modelo: 1.0 si se sustituyó
    neutral: bool = False  # sin datos: se usó 1 (sin cambio)
    note: str | None = None


@dataclass(frozen=True)
class BeneishScore:
    value: float | None
    flagged: bool | None  # True si M > −1.78
    indices: list[BeneishIndex] = field(default_factory=list)
    na_reason: str | None = None


def _share(num: float | None, den: float | None) -> float | None:
    """`num / den` solo con denominador positivo (las razones del modelo no admiten otro)."""
    if num is None or den is None or den <= 0:
        return None
    return num / den


def _index(num: float | None, den: float | None, den_label: str) -> tuple[float | None, str | None]:
    """Índice `num / den` del modelo; sin datos o con denominador ≤ 0, `None` y el motivo."""
    if num is None or den is None:
        return None, "faltan datos"
    if den <= 0:
        return None, f"{den_label} ≤ 0"
    return num / den, None


def _soft_assets(values: Values) -> float | None:
    """Activos distintos de circulantes y PP&E, como fracción del activo total."""
    ca, ppe = values.get("current_assets"), values.get("ppe_net")
    if ca is None or ppe is None:
        return None
    share = _share(ca + ppe, values.get("total_assets"))
    return None if share is None else 1 - share


def _depreciation_rate(values: Values) -> float | None:
    """Depreciación / (depreciación + PP&E neto)."""
    dep, ppe = values.get("depreciation_amortization"), values.get("ppe_net")
    if dep is None or ppe is None:
        return None
    return _share(dep, dep + ppe)


def _leverage_ratio(values: Values) -> float | None:
    """(Pasivo circulante + deuda de largo plazo) / activo total; sin deuda LP reportada, 0."""
    cl = values.get("current_liabilities")
    if cl is None:
        return None
    return _share(cl + (values.get("long_term_debt") or 0.0), values.get("total_assets"))


def beneish(cur: Values, prev: Values | None, *, financial_company: bool = False) -> BeneishScore:
    """M-Score del año `cur` contra el anterior (`prev`), con flujos anuales y saldos al cierre.

    Variables de Beneish (1999); el índice de depreciación usa la D&A (incluye amortización) y
    los devengos, la utilidad neta (no solo la de operaciones continuas).
    """
    if financial_company:
        return BeneishScore(None, None, na_reason=NA_FINANCIAL)
    if prev is None:
        return BeneishScore(None, None, na_reason="falta el año fiscal anterior")
    sales, sales_prev = cur.get("revenue"), prev.get("revenue")
    if sales is None or sales_prev is None or sales <= 0 or sales_prev <= 0:
        return BeneishScore(None, None, na_reason="faltan los ingresos de los dos años")

    def per_sales(values: Values, key: str, revenue: float) -> float | None:
        value = values.get(key)
        return None if value is None else value / revenue

    gm, gm_prev = _gross_margin(cur), _gross_margin(prev)
    ni, cfo = cur.get("net_income"), cur.get("operating_cash_flow")
    accruals = None if ni is None or cfo is None else ni - cfo
    raw: dict[str, tuple[float | None, str | None]] = {
        "dsri": _index(
            per_sales(cur, "receivables", sales),
            per_sales(prev, "receivables", sales_prev),
            "cuentas por cobrar del año anterior",
        ),
        # Margen anterior / actual: sube cuando el margen se deteriora.
        "gmi": _index(gm_prev, gm, "margen bruto del año")
        if gm_prev is None or gm_prev > 0
        else (None, "margen bruto del año anterior ≤ 0"),
        "aqi": _index(
            _soft_assets(cur), _soft_assets(prev), "activo no circulante sin PP&E del año anterior"
        ),
        "sgi": (sales / sales_prev, None),
        # Tasa anterior / actual: sube cuando la empresa deprecia más lento.
        "depi": _index(_depreciation_rate(prev), _depreciation_rate(cur), "depreciación del año"),
        "sgai": _index(
            per_sales(cur, "sga", sales),
            per_sales(prev, "sga", sales_prev),
            "gasto de venta y administración del año anterior",
        ),
        "lvgi": _index(
            _leverage_ratio(cur), _leverage_ratio(prev), "apalancamiento del año anterior"
        ),
        # Devengos (utilidad − flujo operativo) / activo: pueden ser negativos.
        "tata": _index(accruals, cur.get("total_assets"), "activo total"),
    }

    indices: list[BeneishIndex] = []
    missing: list[str] = []
    for key in BENEISH_WEIGHTS:
        value, note = raw[key]
        if value is None:
            missing.append(key)
            indices.append(BeneishIndex(key, None if key in BENEISH_REQUIRED else 1.0, True, note))
        else:
            indices.append(BeneishIndex(key, value))
    required = [k for k in missing if k in BENEISH_REQUIRED]
    if required or len(missing) > BENEISH_MAX_NEUTRAL:
        names = ", ".join(k.upper() for k in missing)
        clean = [
            BeneishIndex(i.key, None if i.neutral else i.value, False, i.note) for i in indices
        ]
        return BeneishScore(None, None, clean, f"faltan datos para {names}")
    value = BENEISH_INTERCEPT + sum(
        BENEISH_WEIGHTS[i.key] * i.value for i in indices if i.value is not None
    )
    return BeneishScore(value, value > BENEISH_THRESHOLD, indices)
