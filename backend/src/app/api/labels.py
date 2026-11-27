"""Etiquetas en español y formato de partidas y ratios (PLAN.md 1.5, 1.6 y 1.17)."""

from typing import Literal

Format = Literal["currency", "per_share", "shares", "percent", "multiple", "ratio", "days"]

# Estados financieros: (concepto, etiqueta, formato) en el orden de PLAN.md 1.5.
STATEMENTS: dict[str, list[tuple[str, str, Format]]] = {
    "income": [
        ("revenue", "Ingresos", "currency"),
        ("cost_of_revenue", "Costo de ventas", "currency"),
        ("gross_profit", "Utilidad bruta", "currency"),
        ("research_development", "Investigación y desarrollo", "currency"),
        ("sga", "Gastos de venta, generales y de administración", "currency"),
        ("operating_income", "Utilidad operativa (EBIT)", "currency"),
        ("depreciation_amortization", "Depreciación y amortización", "currency"),
        ("ebitda", "EBITDA", "currency"),
        ("interest_expense", "Gasto por intereses", "currency"),
        ("pretax_income", "Utilidad antes de impuestos", "currency"),
        ("income_tax", "Impuestos", "currency"),
        ("net_income", "Utilidad neta", "currency"),
        ("eps_basic", "EPS básico", "per_share"),
        ("eps_diluted", "EPS diluido", "per_share"),
        ("diluted_shares", "Acciones diluidas promedio", "shares"),
        ("dividends_per_share", "Dividendo por acción", "per_share"),
    ],
    "balance": [
        ("cash", "Efectivo y equivalentes", "currency"),
        ("short_term_investments", "Inversiones de corto plazo", "currency"),
        ("cash_and_sti", "Efectivo e inversiones CP", "currency"),
        ("receivables", "Cuentas por cobrar", "currency"),
        ("inventory", "Inventarios", "currency"),
        ("current_assets", "Activo circulante", "currency"),
        ("ppe_net", "Propiedad, planta y equipo", "currency"),
        ("goodwill", "Goodwill", "currency"),
        ("intangibles", "Intangibles", "currency"),
        ("total_assets", "Activo total", "currency"),
        ("payables", "Cuentas por pagar", "currency"),
        ("current_liabilities", "Pasivo circulante", "currency"),
        ("short_term_debt", "Deuda de corto plazo", "currency"),
        ("long_term_debt", "Deuda de largo plazo", "currency"),
        ("total_debt", "Deuda total", "currency"),
        ("total_liabilities", "Pasivo total", "currency"),
        ("equity", "Capital contable", "currency"),
        ("retained_earnings", "Utilidades retenidas", "currency"),
        ("minority_interest", "Interés minoritario", "currency"),
    ],
    "cashflow": [
        ("operating_cash_flow", "Flujo operativo (CFO)", "currency"),
        ("capex", "CapEx", "currency"),
        ("fcf", "Flujo libre (FCF)", "currency"),
        ("acquisitions", "Adquisiciones", "currency"),
        ("dividends_paid", "Dividendos pagados", "currency"),
        ("buybacks", "Recompras", "currency"),
        ("stock_issued", "Emisión de acciones", "currency"),
        ("debt_issued", "Emisión de deuda", "currency"),
        ("debt_repaid", "Pago de deuda", "currency"),
        ("sbc", "Compensación en acciones (SBC)", "currency"),
    ],
}

STATEMENT_LABELS = {
    "income": "Estado de resultados",
    "balance": "Balance general",
    "cashflow": "Flujo de efectivo",
}

_CAGR: list[tuple[str, str, Format]] = [
    (f"{concept}_cagr_{n}y", f"CAGR {label} {n}A", "percent")
    for concept, label in (
        ("revenue", "ingresos"),
        ("eps_diluted", "EPS"),
        ("fcf", "FCF"),
        ("dividends_per_share", "DPS"),
    )
    for n in (3, 5, 10)
]

# Ratios agrupados por categoría (PLAN.md 1.6): (clave, etiqueta, formato).
RATIO_GROUPS: list[tuple[str, str, list[tuple[str, str, Format]]]] = [
    (
        "valoracion",
        "Valoración",
        [
            ("market_cap", "Market cap", "currency"),
            ("enterprise_value", "Enterprise Value", "currency"),
            ("pe", "P/E (TTM)", "multiple"),
            ("peg", "PEG", "multiple"),
            ("pb", "P/B", "multiple"),
            ("ps", "P/S", "multiple"),
            ("p_fcf", "P/FCF", "multiple"),
            ("ev_ebitda", "EV/EBITDA", "multiple"),
            ("ev_ebit", "EV/EBIT", "multiple"),
            ("ev_sales", "EV/Ventas", "multiple"),
            ("earnings_yield", "Earnings yield", "percent"),
            ("fcf_yield", "FCF yield", "percent"),
            ("dividend_yield", "Dividend yield", "percent"),
        ],
    ),
    (
        "rentabilidad",
        "Rentabilidad",
        [
            ("gross_margin", "Margen bruto", "percent"),
            ("operating_margin", "Margen operativo", "percent"),
            ("ebitda_margin", "Margen EBITDA", "percent"),
            ("net_margin", "Margen neto", "percent"),
            ("fcf_margin", "Margen FCF", "percent"),
            ("roe", "ROE", "percent"),
            ("roa", "ROA", "percent"),
            ("roic", "ROIC", "percent"),
        ],
    ),
    (
        "crecimiento",
        "Crecimiento",
        [
            ("revenue_growth", "Ingresos (YoY)", "percent"),
            ("eps_growth", "EPS (YoY)", "percent"),
            ("fcf_growth", "FCF (YoY)", "percent"),
            ("dps_growth", "Dividendo por acción (YoY)", "percent"),
            ("bvps_growth", "Valor en libros por acción (YoY)", "percent"),
            ("share_change", "Cambio en acciones diluidas", "percent"),
            *_CAGR,
        ],
    ),
    (
        "liquidez",
        "Liquidez",
        [
            ("current_ratio", "Razón circulante", "ratio"),
            ("quick_ratio", "Prueba ácida", "ratio"),
            ("cash_ratio", "Razón de efectivo", "ratio"),
        ],
    ),
    (
        "solvencia",
        "Solvencia y apalancamiento",
        [
            ("debt_to_equity", "Deuda / Capital", "ratio"),
            ("debt_to_assets", "Deuda / Activos", "ratio"),
            ("net_debt_to_ebitda", "Deuda neta / EBITDA", "multiple"),
            ("interest_coverage", "Cobertura de intereses", "multiple"),
        ],
    ),
    (
        "eficiencia",
        "Eficiencia",
        [
            ("asset_turnover", "Rotación de activos", "ratio"),
            ("inventory_turnover", "Rotación de inventario", "ratio"),
            ("dio", "DIO", "days"),
            ("dso", "DSO", "days"),
            ("dpo", "DPO", "days"),
            ("cash_conversion_cycle", "Ciclo de conversión de efectivo", "days"),
        ],
    ),
    (
        "accionista",
        "Retorno al accionista y calidad",
        [
            ("payout", "Payout", "percent"),
            ("fcf_payout", "FCF payout", "percent"),
            ("buyback_yield", "Buyback yield", "percent"),
            ("shareholder_yield", "Shareholder yield", "percent"),
            ("cash_conversion", "Conversión de caja (CFO / UN)", "ratio"),
            ("accruals_ratio", "Ratio de accruals", "percent"),
            ("sbc_to_revenue", "SBC / Ingresos", "percent"),
        ],
    ),
]

# Métricas que dependen del precio: se calculan al vuelo con `valuation_metrics` y su historia es
# trimestral. Buyback y shareholder yield van en otro grupo, pero también usan el market cap.
VALUATION_KEYS = frozenset(
    [*(key for key, _, _ in RATIO_GROUPS[0][2]), "buyback_yield", "shareholder_yield"]
)
