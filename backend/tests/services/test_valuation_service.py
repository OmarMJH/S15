"""Supuestos precargados de la valoración cuando falta algún dato."""

from dataclasses import replace
from datetime import date

import pytest

from app.services.valuation import (
    DEFAULT_RISK_FREE,
    DEFAULT_TAX,
    NA_FINANCIAL_DCF,
    ValuationData,
    default_assumptions,
    evaluate,
)

DATA = ValuationData(
    price=50.0,
    price_date=date(2025, 3, 3),
    period_end=date(2024, 12, 31),
    financial=False,
    shares=10.0,
    net_debt=100.0,
    total_debt=200.0,
    market_cap=500.0,
    eps=4.0,
    bvps=30.0,
    ebitda=120.0,
    fcf_ttm=60.0,
    fcf_avg3=None,
    dps=1.0,
    interest=10.0,
    debt_year_ago=200.0,
    income_tax=20.0,
    pretax_income=100.0,
    revenue_cagr_5y=0.30,
    revenue_cagr_3y=0.2,
    dps_cagr_5y=0.02,
    fcf_history=[],
)


def test_con_datos_completos() -> None:
    a, notes = default_assumptions(DATA, risk_free=0.045, risk_free_date=date(2025, 3, 3), beta=1.2)

    assert a.growth_high == 0.15  # promedio de 20 % y 30 %, acotado a 15 %
    assert notes["growth_high"] == (
        "Promedio del CAGR de ingresos (3 años 20.0%, 5 años 30.0%), acotado a 0–15 %."
    )
    assert a.risk_free == 0.045
    assert a.beta == pytest.approx(2 / 3 * 1.2 + 1 / 3)  # Blume
    assert "(1.20)" in notes["beta"]
    assert a.cost_of_debt == pytest.approx(0.05)
    assert a.tax_rate == pytest.approx(0.2)
    assert a.ddm_growth == pytest.approx(0.02)


def test_sin_datos_usa_referencias_y_lo_dice() -> None:
    data = replace(
        DATA,
        interest=None,
        income_tax=None,
        revenue_cagr_5y=None,
        revenue_cagr_3y=None,
        dps_cagr_5y=None,
    )

    a, notes = default_assumptions(data, risk_free=None, risk_free_date=None, beta=None)

    assert a.risk_free == DEFAULT_RISK_FREE
    assert "FRED_API_KEY" in notes["risk_free"]
    assert a.beta == 1.0
    assert a.growth_high == 0.05
    assert a.cost_of_debt == pytest.approx(DEFAULT_RISK_FREE + 0.01)
    assert a.tax_rate == DEFAULT_TAX
    assert notes["tax_rate"].startswith("Sin tasa efectiva")


def test_dcf_no_aplica_a_financieras_ni_sin_fcf() -> None:
    a, _ = default_assumptions(DATA, risk_free=0.04, risk_free_date=None, beta=1.0)

    financial = evaluate(replace(DATA, financial=True), a)
    assert (financial.result, financial.na_reason) == (None, NA_FINANCIAL_DCF)
    assert financial.ddm.ok  # el DDM sí aplica
    avg3 = evaluate(DATA, replace(a, fcf_base_kind="avg3"))
    assert avg3.na_reason == "falta el FCF de 3 años"
    assert avg3.grid == []
    no_cash = evaluate(replace(DATA, net_debt=None), a)
    assert no_cash.na_reason == "falta el efectivo para la deuda neta"
    assert evaluate(DATA, a).dcf_range is not None


def test_crecimiento_promedia_3_y_5_anos() -> None:
    a, _ = default_assumptions(
        replace(DATA, revenue_cagr_5y=0.129, revenue_cagr_3y=-0.05),
        risk_free=0.04,
        risk_free_date=None,
        beta=1.0,
    )
    assert a.growth_high == pytest.approx((0.129 - 0.05) / 2)


def test_comparables_con_la_mediana_de_los_pares() -> None:
    from app.services.valuation import comparables

    peers = [
        {"pe": 10.0, "ev_ebitda": 8.0, "p_fcf": 12.0},
        {"pe": 20.0, "ev_ebitda": 10.0, "p_fcf": None},
        {"pe": 15.0, "ev_ebitda": 12.0, "p_fcf": -5.0},  # P/FCF negativo: no cuenta
        {"pe": -3.0, "ev_ebitda": None, "p_fcf": 20.0},
    ]

    pe, ev_ebitda, p_fcf = comparables(DATA, peers)

    assert (pe.peers, pe.median) == (3, 15.0)
    assert pe.implied_median == pytest.approx(15.0 * 4.0)  # × EPS
    assert (pe.p25, pe.p75) == (12.5, 17.5)
    assert pe.implied_p25 == pytest.approx(12.5 * 4.0)
    assert ev_ebitda.implied_median == pytest.approx((10.0 * 120.0 - 100.0) / 10.0)
    assert (p_fcf.peers, p_fcf.median, p_fcf.implied_median) == (2, None, None)  # < 3 pares
    financial = comparables(replace(DATA, financial=True), peers)
    assert financial[1].peers == 0
