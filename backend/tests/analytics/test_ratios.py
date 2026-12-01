import math

import pytest

from app.analytics.ratios import (
    NA_FINANCIAL,
    Metric,
    cagr,
    cagr_metrics,
    fundamental_metrics,
    growth,
    ratio,
    valuation_metrics,
)

# Empresa de ejemplo con cifras redondas; los valores esperados se calcularon a mano.
CUR = {
    "revenue": 1000.0,
    "cost_of_revenue": 600.0,
    "operating_income": 200.0,
    "depreciation_amortization": 50.0,
    "net_income": 150.0,
    "pretax_income": 190.0,
    "income_tax": 40.0,
    "interest_expense": 10.0,
    "eps_diluted": 1.5,
    "diluted_shares": 100.0,
    "operating_cash_flow": 220.0,
    "capex": 70.0,
    "dividends_paid": 60.0,
    "sbc": 20.0,
    "equity": 500.0,
    "total_assets": 2000.0,
    "long_term_debt": 300.0,
    "short_term_debt": 50.0,
    "cash": 100.0,
    "short_term_investments": 50.0,
    "receivables": 120.0,
    "inventory": 80.0,
    "payables": 90.0,
    "current_assets": 600.0,
    "current_liabilities": 400.0,
}
PREV = {
    "revenue": 800.0,
    "eps_diluted": 1.2,
    "diluted_shares": 102.0,
    "equity": 400.0,
    "total_assets": 1800.0,
    "inventory": 70.0,
    "operating_cash_flow": 180.0,
    "capex": 60.0,
}


def value(metric: Metric) -> float:
    assert metric.value is not None, metric.na_reason
    return metric.value


def test_ratio_con_datos_faltantes_o_denominador_cero() -> None:
    assert ratio(None, 10) == Metric(None, "faltan datos")
    assert ratio(10, 0) == Metric(None, "denominador cero")
    assert ratio(10, -1, positive_den="EPS ≤ 0") == Metric(None, "EPS ≤ 0")
    assert ratio(10, 4) == Metric(2.5)


def test_crecimiento_y_cagr() -> None:
    assert value(growth(120, 100)) == pytest.approx(0.2)
    assert growth(120, 0).na_reason == "base ≤ 0"
    assert growth(120, -10).na_reason == "base ≤ 0"
    assert value(cagr(121, 100, 2)) == pytest.approx(0.1)
    assert cagr(-5, 100, 2).na_reason == "valor inicial o final ≤ 0"


def test_cagr_con_historia_corta_es_na() -> None:
    # CAGR a 5 años con 3 años de datos → N/A (PLAN.md 5.5)
    out = cagr_metrics({2022: 100.0, 2023: 110.0, 2024: 121.0}, years=(2, 5))
    assert value(out[2]) == pytest.approx(0.1)
    assert out[5].na_reason == "historia insuficiente"


def test_metricas_fundamentales_calculadas_a_mano() -> None:
    m = fundamental_metrics(CUR, PREV)

    assert value(m["gross_margin"]) == pytest.approx(0.40)
    assert value(m["operating_margin"]) == pytest.approx(0.20)
    assert value(m["ebitda_margin"]) == pytest.approx(0.25)
    assert value(m["net_margin"]) == pytest.approx(0.15)
    assert value(m["fcf_margin"]) == pytest.approx(0.15)
    assert value(m["roe"]) == pytest.approx(150 / 450)
    assert value(m["roa"]) == pytest.approx(150 / 1900)
    tax = 40 / 190
    assert value(m["roic"]) == pytest.approx(200 * (1 - tax) / (350 + 500 - 150))
    assert value(m["revenue_growth"]) == pytest.approx(0.25)
    assert value(m["eps_growth"]) == pytest.approx(0.25)
    assert value(m["fcf_growth"]) == pytest.approx(150 / 120 - 1)
    assert value(m["share_change"]) == pytest.approx(100 / 102 - 1)
    assert value(m["current_ratio"]) == pytest.approx(1.5)
    assert value(m["quick_ratio"]) == pytest.approx((150 + 120) / 400)
    assert value(m["cash_ratio"]) == pytest.approx(150 / 400)
    assert value(m["debt_to_equity"]) == pytest.approx(0.7)
    assert value(m["debt_to_assets"]) == pytest.approx(0.175)
    assert value(m["net_debt_to_ebitda"]) == pytest.approx(0.8)
    assert value(m["interest_coverage"]) == pytest.approx(20.0)
    assert value(m["asset_turnover"]) == pytest.approx(1000 / 1900)
    assert value(m["inventory_turnover"]) == pytest.approx(8.0)
    assert value(m["dio"]) == pytest.approx(45.625)
    assert value(m["dso"]) == pytest.approx(43.8)
    assert value(m["dpo"]) == pytest.approx(54.75)
    assert value(m["cash_conversion_cycle"]) == pytest.approx(45.625 + 43.8 - 54.75)
    assert value(m["payout"]) == pytest.approx(0.4)
    assert value(m["fcf_payout"]) == pytest.approx(0.4)
    assert value(m["cash_conversion"]) == pytest.approx(220 / 150)
    assert value(m["accruals_ratio"]) == pytest.approx((150 - 220) / 1900)
    assert value(m["sbc_to_revenue"]) == pytest.approx(0.02)


def test_capital_contable_negativo_deja_roe_y_pb_en_na() -> None:
    # Caso McDonald's (PLAN.md 5.3)
    cur = {**CUR, "equity": -3000.0}
    prev = {**PREV, "equity": -2500.0}

    m = fundamental_metrics(cur, prev)
    v = valuation_metrics(price=30.0, shares=100.0, ttm=cur, balance=cur)

    assert m["roe"].na_reason == "capital contable ≤ 0"
    assert m["debt_to_equity"].na_reason == "capital contable ≤ 0"
    assert v["pb"].na_reason == "capital contable ≤ 0"


def test_eps_negativo_deja_pe_y_peg_en_na() -> None:
    ttm = {**CUR, "eps_diluted": -0.5}
    v = valuation_metrics(price=30.0, shares=100.0, ttm=ttm, balance=CUR, eps_growth_pct=10.0)
    assert v["pe"] == Metric(None, "EPS ≤ 0")
    assert v["peg"] == Metric(None, "EPS ≤ 0")


def test_financieras_no_tienen_metricas_que_no_aplican() -> None:
    # Caso JPMorgan (PLAN.md 5.3)
    m = fundamental_metrics(CUR, PREV, financial_company=True)
    v = valuation_metrics(price=30.0, shares=100.0, ttm=CUR, balance=CUR, financial_company=True)

    for key in ("gross_margin", "ebitda_margin", "current_ratio", "inventory_turnover", "roic"):
        assert m[key].na_reason == NA_FINANCIAL, key
    for key in ("enterprise_value", "ev_ebitda", "ev_sales"):
        assert v[key].na_reason == NA_FINANCIAL, key
    assert v["pe"].ok  # el P/E sí aplica


def test_ningun_ratio_es_infinito_con_ceros() -> None:
    zeros = dict.fromkeys(CUR, 0.0)
    m = fundamental_metrics(zeros, dict.fromkeys(PREV, 0.0))
    v = valuation_metrics(price=0.0, shares=0.0, ttm=zeros, balance=zeros)

    for metric in [*m.values(), *v.values()]:
        assert metric.value is None or math.isfinite(metric.value)


def test_sin_gasto_por_intereses() -> None:
    m = fundamental_metrics({**CUR, "interest_expense": 0.0}, PREV)
    assert m["interest_coverage"].na_reason == "sin gasto por intereses"


def test_conceptos_derivados_si_la_empresa_no_los_reporta() -> None:
    # Sin gross_profit/ebitda/fcf explícitos se derivan: ingresos − costo, EBIT + D&A, CFO − CapEx
    m = fundamental_metrics(CUR, PREV)
    assert value(m["gross_margin"]) == pytest.approx(0.4)
    explicit = fundamental_metrics({**CUR, "gross_profit": 450.0}, PREV)
    assert value(explicit["gross_margin"]) == pytest.approx(0.45)


def test_multiplos_de_valoracion_calculados_a_mano() -> None:
    ttm = {**CUR, "buybacks": 100.0, "stock_issued": 10.0}

    v = valuation_metrics(
        price=30.0, shares=100.0, ttm=ttm, balance=CUR, dps_ttm=0.6, eps_growth_pct=10.0
    )

    assert value(v["market_cap"]) == 3000.0
    assert value(v["enterprise_value"]) == pytest.approx(3000 + 350 - 150)
    assert value(v["pe"]) == pytest.approx(20.0)
    assert value(v["peg"]) == pytest.approx(2.0)
    assert value(v["pb"]) == pytest.approx(6.0)
    assert value(v["ps"]) == pytest.approx(3.0)
    assert value(v["p_fcf"]) == pytest.approx(20.0)
    assert value(v["ev_ebitda"]) == pytest.approx(12.8)
    assert value(v["ev_ebit"]) == pytest.approx(16.0)
    assert value(v["ev_sales"]) == pytest.approx(3.2)
    assert value(v["earnings_yield"]) == pytest.approx(200 / 3200)
    assert value(v["fcf_yield"]) == pytest.approx(0.05)
    assert value(v["dividend_yield"]) == pytest.approx(0.02)
    assert value(v["buyback_yield"]) == pytest.approx(0.03)
    assert value(v["shareholder_yield"]) == pytest.approx(0.05)


def test_sin_utilidad_de_operacion_el_ebit_es_antes_de_impuestos_mas_intereses() -> None:
    # Caso XOM: no reporta utilidad de operación. EBIT = 190 + 10 = 200, como si la reportara.
    no_op = {k: v for k, v in CUR.items() if k != "operating_income"}

    v = valuation_metrics(price=30.0, shares=100.0, ttm=no_op, balance=no_op, dps_ttm=0.0)
    m = fundamental_metrics(no_op, PREV)

    assert value(v["ev_ebit"]) == pytest.approx(16.0)
    assert value(v["earnings_yield"]) == pytest.approx(200 / 3200)
    assert value(m["interest_coverage"]) == pytest.approx(20.0)
    assert value(m["ebitda_margin"]) == pytest.approx(0.25)
    # El margen operativo solo usa la utilidad de operación reportada.
    assert m["operating_margin"].na_reason == "faltan datos"
    no_interest = {k: v for k, v in no_op.items() if k != "interest_expense"}
    assert (
        valuation_metrics(
            price=30.0, shares=100.0, ttm=no_interest, balance=no_interest, dps_ttm=0.0
        )["ev_ebit"].na_reason
        == "faltan datos"
    )


def test_sin_dividendos_el_yield_es_cero() -> None:
    # Caso Amazon (PLAN.md 5.3)
    v = valuation_metrics(price=30.0, shares=100.0, ttm=CUR, balance=CUR, dps_ttm=0.0)
    assert v["dividend_yield"] == Metric(0.0)


# --- Screener ----------------------------------------------------------------------------


def test_retorno_sobre_capital_de_greenblatt() -> None:
    from app.analytics.ratios import return_on_capital

    values = {
        "operating_income": 120.0,
        "current_assets": 300.0,
        "current_liabilities": 200.0,
        "ppe_net": 500.0,
    }
    assert return_on_capital(values).value == pytest.approx(120 / 600)
    assert return_on_capital({**values, "ppe_net": None}).na_reason == "faltan datos"
    assert return_on_capital({**values, "current_liabilities": 900.0}).na_reason == (
        "capital invertido ≤ 0"
    )
    assert return_on_capital(values, financial_company=True).na_reason == "no aplica a financieras"
    no_op = {**values, "operating_income": None, "pretax_income": 110.0, "interest_expense": 10.0}
    assert return_on_capital(no_op).value == pytest.approx(120 / 600)


def test_estabilidad_es_la_desviacion_estandar_muestral() -> None:
    from app.analytics.ratios import stability

    assert stability([0.2, 0.22, 0.18, 0.2, None], min_points=4).value == pytest.approx(
        (0.0008 / 3) ** 0.5
    )
    assert stability([0.3] * 5, min_points=4).value == 0.0
    assert stability([0.2, None, 0.3], min_points=4).na_reason == "historia insuficiente"
