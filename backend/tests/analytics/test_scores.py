"""Scores de calidad contra cálculos a mano (PLAN.md 1.8 y 5.1)."""

import pytest

from app.analytics.ratios import NA_FINANCIAL
from app.analytics.scores import altman_z, is_manufacturer, piotroski, zone_for

PREV2 = {"total_assets": 1000.0}
PREV = {
    "total_assets": 1100.0,
    "net_income": 55.0,
    "revenue": 1000.0,
    "cost_of_revenue": 600.0,
    "operating_cash_flow": 80.0,
    "long_term_debt": 300.0,
    "current_assets": 400.0,
    "current_liabilities": 250.0,
    "diluted_shares": 100.0,
}
CUR = {
    "total_assets": 1200.0,
    "net_income": 77.0,
    "revenue": 1150.0,
    "cost_of_revenue": 667.0,
    "operating_cash_flow": 110.0,
    "long_term_debt": 280.0,
    "current_assets": 480.0,
    "current_liabilities": 280.0,
    "diluted_shares": 98.0,
}


def test_piotroski_9_de_9() -> None:
    result = piotroski(CUR, PREV, PREV2)

    assert (result.score, result.evaluated, result.na_reason) == (9, 9, None)
    by_key = {c.key: c for c in result.criteria}
    assert by_key["roa_positive"].current == pytest.approx(77 / 1100)
    assert by_key["roa_improved"].previous == pytest.approx(55 / 1000)
    assert by_key["leverage_down"].current == pytest.approx(280 / 1150)
    assert by_key["leverage_down"].previous == pytest.approx(300 / 1050)
    assert by_key["current_ratio_up"].current == pytest.approx(480 / 280)
    assert by_key["gross_margin_up"].current == pytest.approx(483 / 1150)
    assert by_key["asset_turnover_up"].current == pytest.approx(1150 / 1100)
    assert by_key["cfo_positive"].previous == 80.0
    assert [c.group for c in result.criteria].count("rentabilidad") == 4


def test_piotroski_con_perdida_y_dilucion() -> None:
    cur = {**CUR, "net_income": -10.0, "diluted_shares": 105.0, "long_term_debt": 400.0}

    result = piotroski(cur, PREV, PREV2)

    failed = {c.key for c in result.criteria if c.passed is False}
    assert failed == {"roa_positive", "roa_improved", "no_dilution", "leverage_down"}
    assert result.score == 5


def test_piotroski_sin_deuda_ninguno_de_los_dos_anos_cuenta() -> None:
    cur = {k: v for k, v in CUR.items() if k != "long_term_debt"}
    prev = {k: v for k, v in PREV.items() if k != "long_term_debt"}

    result = piotroski(cur, prev, PREV2)

    leverage = next(c for c in result.criteria if c.key == "leverage_down")
    assert (leverage.passed, leverage.current, leverage.previous) == (True, 0.0, 0.0)


def test_piotroski_sin_suficiente_historia_es_na() -> None:
    result = piotroski(CUR, PREV, None)

    assert result.score is None
    assert result.evaluated == 6
    assert result.na_reason is not None
    assert result.na_reason.startswith("faltan datos: ROA mayor que el año anterior")
    assert "Rotación de activos mayor" in result.na_reason


def test_piotroski_con_un_criterio_faltante_puntua_sobre_ocho() -> None:
    cur = {k: v for k, v in CUR.items() if k != "cost_of_revenue"}

    result = piotroski(cur, PREV, PREV2)

    assert (result.score, result.evaluated) == (8, 8)


def test_piotroski_no_aplica_a_financieras() -> None:
    result = piotroski(CUR, PREV, PREV2, financial_company=True)
    assert (result.score, result.na_reason, result.criteria) == (None, NA_FINANCIAL, [])


BALANCE = {
    "total_assets": 1000.0,
    "current_assets": 400.0,
    "current_liabilities": 200.0,
    "retained_earnings": 300.0,
    "operating_income": 150.0,
    "revenue": 1200.0,
    "total_liabilities": 500.0,
    "equity": 500.0,
}


def test_altman_z_original() -> None:
    result = altman_z(BALANCE, market_cap=2000.0, manufacturer=True)

    # 1.2·0.2 + 1.4·0.3 + 3.3·0.15 + 0.6·4 + 1.0·1.2
    assert result.model == "Z"
    assert result.value == pytest.approx(4.755)
    assert result.zone == "segura"
    assert result.components == pytest.approx(
        {"x1": 0.2, "x2": 0.3, "x3": 0.15, "x4": 4.0, "x5": 1.2}
    )


def test_altman_z_doble_prima_usa_capital_en_libros() -> None:
    result = altman_z(BALANCE, market_cap=2000.0, manufacturer=False)

    # 6.56·0.2 + 3.26·0.3 + 6.72·0.15 + 1.05·1
    assert result.model == "Z''"
    assert result.value == pytest.approx(4.348)
    assert set(result.components) == {"x1", "x2", "x3", "x4"}


def test_altman_respaldos_de_ebit_y_pasivo() -> None:
    values = {
        **{k: v for k, v in BALANCE.items() if k not in ("operating_income", "total_liabilities")},
        "pretax_income": 140.0,
        "interest_expense": 10.0,
        "equity": 450.0,
        "minority_interest": 50.0,
    }

    result = altman_z(values, market_cap=2000.0, manufacturer=True)

    assert result.components["x3"] == pytest.approx(0.15)
    assert result.components["x4"] == pytest.approx(4.0)  # pasivo = 1000 − 450 − 50


@pytest.mark.parametrize(
    ("values", "kwargs", "reason"),
    [
        ({**BALANCE, "retained_earnings": None}, {}, "faltan datos para X2"),
        (BALANCE, {"market_cap": None}, "faltan datos para X4"),
        ({**BALANCE, "total_assets": 0.0}, {}, "falta el activo total"),
        (BALANCE, {"financial_company": True}, NA_FINANCIAL),
    ],
)
def test_altman_na(values: dict[str, float | None], kwargs: dict[str, object], reason: str) -> None:
    args: dict[str, object] = {"market_cap": 2000.0, "manufacturer": True, **kwargs}
    result = altman_z(values, **args)  # type: ignore[arg-type]
    assert (result.value, result.zone, result.na_reason) == (None, None, reason)


@pytest.mark.parametrize(
    ("model", "value", "zone"),
    [
        ("Z", 3.0, "segura"),
        ("Z", 2.99, "gris"),
        ("Z", 1.81, "gris"),
        ("Z", 1.8, "peligro"),
        ("Z''", 2.61, "segura"),
        ("Z''", 2.6, "gris"),
        ("Z''", 1.1, "gris"),
        ("Z''", 1.09, "peligro"),
    ],
)
def test_zonas(model: str, value: float, zone: str) -> None:
    assert zone_for(model, value) == zone  # type: ignore[arg-type]


def test_manufactura_por_sic() -> None:
    assert is_manufacturer("3571")
    assert is_manufacturer("2080")
    assert not is_manufacturer("7372")
    assert not is_manufacturer(None)


def test_anos_iguales_no_mejoran_por_ruido_de_punto_flotante() -> None:
    # Una empresa que crece parejo: ROA y márgenes "iguales" salvo el último decimal.
    g = 1.1
    prev = {k: v * g for k, v in PREV.items() if k != "diluted_shares"} | {"diluted_shares": 100.0}
    cur = {k: v * g for k, v in prev.items() if k != "diluted_shares"} | {"diluted_shares": 100.0}
    prev2 = {"total_assets": PREV["total_assets"]}

    result = piotroski(cur, prev, prev2)

    by_key = {c.key: c.passed for c in result.criteria}
    assert by_key["gross_margin_up"] is False
    assert by_key["current_ratio_up"] is False
    assert by_key["no_dilution"] is True
