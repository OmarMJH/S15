"""Ratios fundamentales y múltiplos de valoración (PLAN.md 1.6).

Cada métrica devuelve `Metric(value, na_reason)`. Una métrica sin sentido nunca es infinito ni
error: es N/A con su motivo (PLAN.md 1.2 y 5.5).

Los nombres de conceptos (`revenue`, `net_income`, `total_debt`…) son los de
`app/normalization/concepts.yaml`. Montos de flujo de efectivo como CapEx, dividendos y
recompras llegan en positivo (lo pagado), como los reporta XBRL.
"""

from collections.abc import Mapping
from dataclasses import dataclass

Values = Mapping[str, float | None]

NA_MISSING = "faltan datos"
NA_ZERO = "denominador cero"
NA_FINANCIAL = "no aplica a financieras"


@dataclass(frozen=True)
class Metric:
    value: float | None
    na_reason: str | None = None

    @classmethod
    def na(cls, reason: str) -> "Metric":
        return cls(None, reason)

    @property
    def ok(self) -> bool:
        return self.value is not None


def ratio(
    num: float | None,
    den: float | None,
    *,
    positive_den: str | None = None,
    positive_num: str | None = None,
) -> Metric:
    """`num / den` con N/A explícito.

    `positive_den` / `positive_num`: motivo de N/A si el denominador / numerador es ≤ 0
    (ej. "EPS ≤ 0" para el P/E).
    """
    if num is None or den is None:
        return Metric.na(NA_MISSING)
    if positive_den is not None and den <= 0:
        return Metric.na(positive_den)
    if positive_num is not None and num <= 0:
        return Metric.na(positive_num)
    if den == 0:
        return Metric.na(NA_ZERO)
    return Metric(num / den)


def average(begin: float | None, end: float | None) -> float | None:
    """Promedio del periodo `(saldo inicial + saldo final) / 2` (PLAN.md 1.2)."""
    if begin is None or end is None:
        return None
    return (begin + end) / 2.0


def growth(current: float | None, previous: float | None) -> Metric:
    """Crecimiento `(actual / anterior) − 1`. N/A si la base es ≤ 0."""
    if current is None or previous is None:
        return Metric.na(NA_MISSING)
    if previous <= 0:
        return Metric.na("base ≤ 0")
    return Metric(current / previous - 1.0)


def cagr(end: float | None, start: float | None, years: int) -> Metric:
    """`(final / inicial)^(1/n) − 1`. N/A si algún extremo es ≤ 0 o falta historia."""
    if end is None or start is None:
        return Metric.na("historia insuficiente")
    if start <= 0 or end <= 0:
        return Metric.na("valor inicial o final ≤ 0")
    return Metric((end / start) ** (1.0 / years) - 1.0)


def _sum(*values: float | None) -> float | None:
    if any(v is None for v in values):
        return None
    return float(sum(v for v in values if v is not None))


def _get(values: Values | None, key: str) -> float | None:
    return None if values is None else values.get(key)


def _derived(values: Values, key: str) -> float | None:
    """Toma el concepto o lo deriva de sus componentes si la empresa no lo reporta."""
    value = values.get(key)
    if value is not None:
        return value
    match key:
        case "gross_profit":
            rev, cogs = values.get("revenue"), values.get("cost_of_revenue")
            return None if rev is None or cogs is None else rev - cogs
        case "ebit":
            # Sin utilidad de operación reportada (XOM): antes de impuestos + intereses.
            ebit = values.get("operating_income")
            if ebit is not None:
                return ebit
            pretax, interest = values.get("pretax_income"), values.get("interest_expense")
            return None if pretax is None or interest is None else pretax + interest
        case "ebitda":
            ebit, da = _derived(values, "ebit"), values.get("depreciation_amortization")
            return None if ebit is None or da is None else ebit + da
        case "fcf":
            cfo, capex = values.get("operating_cash_flow"), values.get("capex")
            return None if cfo is None or capex is None else cfo - capex
        case "cash_and_sti":
            cash = values.get("cash")
            if cash is None:
                return None
            return cash + (values.get("short_term_investments") or 0.0)
        case "total_debt":
            parts = [values.get(k) for k in ("long_term_debt", "short_term_debt")]
            if all(p is None for p in parts):
                return None
            return float(sum(p for p in parts if p is not None))
    return None


def derived(values: Values, key: str) -> float | None:
    """Concepto reportado o derivado de sus componentes (EBIT, EBITDA, FCF, deuda total…)."""
    return _derived(values, key)


def effective_tax_rate(income_tax: float | None, pretax_income: float | None) -> Metric:
    """Tasa efectiva acotada a [0, 1]. N/A con utilidad antes de impuestos ≤ 0."""
    m = ratio(income_tax, pretax_income, positive_den="utilidad antes de impuestos ≤ 0")
    if m.value is None:
        return m
    return Metric(min(max(m.value, 0.0), 1.0))


def fundamental_metrics(
    cur: Values, prev: Values | None = None, *, financial_company: bool = False
) -> dict[str, Metric]:
    """Ratios que no dependen del precio para un periodo (FY o TTM).

    `cur` trae flujos del periodo y saldos al cierre; `prev`, lo mismo un año antes (para
    promedios y crecimiento). Con `financial_company`, los ratios que no aplican a bancos y
    aseguradoras (EBITDA, inventarios, liquidez corriente) quedan N/A.
    """
    m: dict[str, Metric] = {}
    revenue = cur.get("revenue")
    net_income = cur.get("net_income")
    ebit = _derived(cur, "ebit")
    ebitda = _derived(cur, "ebitda")
    fcf = _derived(cur, "fcf")
    cfo = cur.get("operating_cash_flow")
    equity = cur.get("equity")
    total_assets = cur.get("total_assets")
    total_debt = _derived(cur, "total_debt")
    cash = _derived(cur, "cash_and_sti")
    cogs = cur.get("cost_of_revenue")

    avg_equity = average(_get(prev, "equity"), equity)
    avg_assets = average(_get(prev, "total_assets"), total_assets)

    # Rentabilidad
    m["gross_margin"] = (
        Metric.na(NA_FINANCIAL)
        if financial_company
        else ratio(_derived(cur, "gross_profit"), revenue, positive_den="ingresos ≤ 0")
    )
    # El margen operativo usa solo la utilidad de operación reportada (sin el respaldo del EBIT).
    m["operating_margin"] = ratio(cur.get("operating_income"), revenue, positive_den="ingresos ≤ 0")
    m["ebitda_margin"] = (
        Metric.na(NA_FINANCIAL)
        if financial_company
        else ratio(ebitda, revenue, positive_den="ingresos ≤ 0")
    )
    m["net_margin"] = ratio(net_income, revenue, positive_den="ingresos ≤ 0")
    m["fcf_margin"] = ratio(fcf, revenue, positive_den="ingresos ≤ 0")
    m["roe"] = ratio(net_income, avg_equity, positive_den="capital contable ≤ 0")
    m["roa"] = ratio(net_income, avg_assets, positive_den="activo total ≤ 0")

    tax = effective_tax_rate(cur.get("income_tax"), cur.get("pretax_income"))
    invested = None if None in (total_debt, equity, cash) else total_debt + equity - cash  # type: ignore[operator]
    if financial_company:
        m["roic"] = Metric.na(NA_FINANCIAL)
    elif ebit is None or tax.value is None:
        m["roic"] = Metric.na(tax.na_reason or NA_MISSING)
    else:
        m["roic"] = ratio(ebit * (1 - tax.value), invested, positive_den="capital invertido ≤ 0")

    # Crecimiento contra el año anterior
    m["revenue_growth"] = growth(revenue, _get(prev, "revenue"))
    m["eps_growth"] = growth(cur.get("eps_diluted"), _get(prev, "eps_diluted"))
    m["fcf_growth"] = growth(fcf, _derived(prev, "fcf") if prev is not None else None)
    m["dps_growth"] = growth(cur.get("dividends_per_share"), _get(prev, "dividends_per_share"))
    bvps = ratio(equity, cur.get("diluted_shares"), positive_den="acciones ≤ 0")
    bvps_prev = (
        ratio(prev.get("equity"), prev.get("diluted_shares"), positive_den="acciones ≤ 0")
        if prev is not None
        else Metric.na(NA_MISSING)
    )
    m["bvps_growth"] = growth(bvps.value, bvps_prev.value)
    shares, shares_prev = cur.get("diluted_shares"), _get(prev, "diluted_shares")
    m["share_change"] = growth(shares, shares_prev)

    # Liquidez
    current_liabilities = cur.get("current_liabilities")
    if financial_company:
        for key in ("current_ratio", "quick_ratio", "cash_ratio"):
            m[key] = Metric.na(NA_FINANCIAL)
    else:
        m["current_ratio"] = ratio(cur.get("current_assets"), current_liabilities)
        receivables = cur.get("receivables")
        quick_assets = None if cash is None or receivables is None else cash + receivables
        m["quick_ratio"] = ratio(quick_assets, current_liabilities)
        m["cash_ratio"] = ratio(cash, current_liabilities)

    # Solvencia
    m["debt_to_equity"] = ratio(total_debt, equity, positive_den="capital contable ≤ 0")
    m["debt_to_assets"] = ratio(total_debt, total_assets, positive_den="activo total ≤ 0")
    net_debt = None if total_debt is None or cash is None else total_debt - cash
    m["net_debt_to_ebitda"] = (
        Metric.na(NA_FINANCIAL)
        if financial_company
        else ratio(net_debt, ebitda, positive_den="EBITDA ≤ 0")
    )
    interest = cur.get("interest_expense")
    m["interest_coverage"] = (
        Metric.na("sin gasto por intereses")
        if interest is not None and interest == 0
        else ratio(ebit, interest, positive_den="gasto por intereses ≤ 0")
    )

    # Eficiencia
    m["asset_turnover"] = ratio(revenue, avg_assets, positive_den="activo total ≤ 0")
    if financial_company:
        for key in ("inventory_turnover", "dio", "dso", "dpo", "cash_conversion_cycle"):
            m[key] = Metric.na(NA_FINANCIAL)
    else:
        avg_inventory = average(_get(prev, "inventory"), cur.get("inventory"))
        inv_turn = ratio(cogs, avg_inventory, positive_den="sin inventario")
        m["inventory_turnover"] = inv_turn
        m["dio"] = ratio(365.0, inv_turn.value) if inv_turn.ok else inv_turn
        dso = ratio(cur.get("receivables"), revenue, positive_den="ingresos ≤ 0")
        m["dso"] = Metric(dso.value * 365.0) if dso.value is not None else dso
        dpo = ratio(cur.get("payables"), cogs, positive_den="costo de ventas ≤ 0")
        m["dpo"] = Metric(dpo.value * 365.0) if dpo.value is not None else dpo
        parts = [m["dio"], m["dso"], m["dpo"]]
        missing = next((p for p in parts if not p.ok), None)
        m["cash_conversion_cycle"] = (
            Metric.na(missing.na_reason or NA_MISSING)
            if missing is not None
            else Metric(m["dio"].value + m["dso"].value - m["dpo"].value)  # type: ignore[operator]
        )

    # Retorno al accionista y calidad de utilidades
    dividends = cur.get("dividends_paid")
    m["payout"] = ratio(dividends, net_income, positive_den="utilidad neta ≤ 0")
    m["fcf_payout"] = ratio(dividends, fcf, positive_den="FCF ≤ 0")
    m["cash_conversion"] = ratio(cfo, net_income, positive_den="utilidad neta ≤ 0")
    accruals = None if net_income is None or cfo is None else net_income - cfo
    m["accruals_ratio"] = ratio(accruals, avg_assets, positive_den="activo total ≤ 0")
    m["sbc_to_revenue"] = ratio(cur.get("sbc"), revenue, positive_den="ingresos ≤ 0")
    return m


def cagr_metrics(
    series_by_year: Mapping[int, float | None], years: tuple[int, ...] = (3, 5, 10)
) -> dict[int, Metric]:
    """CAGR a 3/5/10 años sobre una serie anual {año fiscal: valor}, terminando en el último año."""
    if not series_by_year:
        return {n: Metric.na("historia insuficiente") for n in years}
    last_year = max(series_by_year)
    return {
        n: cagr(series_by_year.get(last_year), series_by_year.get(last_year - n), n) for n in years
    }


# --- Valoración (depende del precio) -----------------------------------------------------


def valuation_metrics(
    *,
    price: float | None,
    shares: float | None,
    ttm: Values,
    balance: Values,
    dps_ttm: float | None = None,
    eps_growth_pct: float | None = None,
    financial_company: bool = False,
) -> dict[str, Metric]:
    """Múltiplos al precio del día (PLAN.md 1.6). Se calculan al vuelo, no se guardan.

    `ttm`: flujos de los últimos 12 meses; `balance`: último saldo reportado;
    `eps_growth_pct`: crecimiento anual esperado del EPS en % (para el PEG).
    """
    m: dict[str, Metric] = {}
    market_cap = price * shares if price is not None and shares is not None else None
    m["market_cap"] = Metric(market_cap) if market_cap is not None else Metric.na(NA_MISSING)

    total_debt = _derived(balance, "total_debt")
    cash = _derived(balance, "cash_and_sti")
    if financial_company:
        ev: float | None = None
        m["enterprise_value"] = Metric.na(NA_FINANCIAL)
    elif market_cap is None or total_debt is None or cash is None:
        ev = None
        m["enterprise_value"] = Metric.na(NA_MISSING)
    else:
        extras = (balance.get("minority_interest") or 0.0) + (balance.get("preferred_stock") or 0.0)
        ev = market_cap + total_debt - cash + extras
        m["enterprise_value"] = Metric(ev)

    pe = ratio(price, ttm.get("eps_diluted"), positive_den="EPS ≤ 0")
    m["pe"] = pe
    if not pe.ok:
        m["peg"] = pe
    else:
        m["peg"] = ratio(pe.value, eps_growth_pct, positive_den="crecimiento esperado ≤ 0")
    m["pb"] = ratio(market_cap, balance.get("equity"), positive_den="capital contable ≤ 0")
    m["ps"] = ratio(market_cap, ttm.get("revenue"), positive_den="ingresos ≤ 0")
    fcf = _derived(ttm, "fcf")
    m["p_fcf"] = ratio(market_cap, fcf, positive_den="FCF ≤ 0")

    if financial_company:
        for key in ("ev_ebitda", "ev_ebit", "ev_sales", "earnings_yield"):
            m[key] = Metric.na(NA_FINANCIAL)
    else:
        m["ev_ebitda"] = ratio(ev, _derived(ttm, "ebitda"), positive_den="EBITDA ≤ 0")
        ebit = _derived(ttm, "ebit")
        m["ev_ebit"] = ratio(ev, ebit, positive_den="EBIT ≤ 0")
        m["ev_sales"] = ratio(ev, ttm.get("revenue"), positive_den="ingresos ≤ 0")
        m["earnings_yield"] = ratio(ebit, ev, positive_den="EV ≤ 0")

    m["fcf_yield"] = ratio(fcf, market_cap, positive_den="market cap ≤ 0")
    dividend_yield = (
        Metric(0.0) if dps_ttm == 0 else ratio(dps_ttm, price, positive_den="precio ≤ 0")
    )
    m["dividend_yield"] = dividend_yield
    buybacks, issued = ttm.get("buybacks"), ttm.get("stock_issued")
    net_buybacks = None if buybacks is None else buybacks - (issued or 0.0)
    buyback_yield = ratio(net_buybacks, market_cap, positive_den="market cap ≤ 0")
    m["buyback_yield"] = buyback_yield
    m["shareholder_yield"] = (
        Metric(dividend_yield.value + buyback_yield.value)  # type: ignore[operator]
        if dividend_yield.ok and buyback_yield.ok
        else Metric.na(dividend_yield.na_reason or buyback_yield.na_reason or NA_MISSING)
    )
    return m


# --- Screener ----------------------------------------------------------------------------


def return_on_capital(values: Values, *, financial_company: bool = False) -> Metric:
    """Retorno sobre capital de Greenblatt: EBIT / (capital de trabajo neto + activo fijo neto).

    `values`: EBIT de 12 meses y saldos al cierre. Es la segunda pata del Magic Formula.
    """
    if financial_company:
        return Metric.na(NA_FINANCIAL)
    ca, cl, ppe = (values.get(k) for k in ("current_assets", "current_liabilities", "ppe_net"))
    capital = None if ca is None or cl is None or ppe is None else ca - cl + ppe
    return ratio(_derived(values, "ebit"), capital, positive_den="capital invertido ≤ 0")


def stability(series: list[float | None], *, min_points: int) -> Metric:
    """Desviación estándar muestral de una serie (ej. el margen operativo de 5 años).

    Mide qué tan estable es: 0 = idéntico todos los años. N/A con menos de `min_points` datos.
    """
    values = [v for v in series if v is not None]
    if len(values) < min_points:
        return Metric.na("historia insuficiente")
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return Metric(variance**0.5)
