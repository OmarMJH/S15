"""Valoración contra cálculos a mano (PLAN.md 5.1 y 5.4: DCF ±1e-6)."""

from dataclasses import replace

import pytest

from app.analytics.valuation import (
    DcfAssumptions,
    capm,
    dcf,
    dcf_check,
    ddm,
    graham_number,
    growth_path,
    implied_growth,
    implied_price,
    multiple_stats,
    sensitivity,
    wacc,
)

BASE = DcfAssumptions(
    fcf_base=100.0,
    growth_high=0.10,
    years_high=2,
    years_fade=2,
    terminal_growth=0.02,
    wacc=0.08,
    net_debt=50.0,
    shares=10.0,
)


def test_crecimiento_por_etapas() -> None:
    assert growth_path(BASE) == pytest.approx([0.10, 0.10, 0.06, 0.02])
    assert growth_path(replace(BASE, years_fade=0)) == [0.10, 0.10]


def test_dcf_calculado_a_mano() -> None:
    result = dcf(BASE)

    assert [p.fcf for p in result.projection] == pytest.approx([110, 121, 128.26, 130.8252])
    assert [p.present_value for p in result.projection] == pytest.approx(
        [101.851852, 103.737997, 101.816923, 96.160427], abs=1e-6
    )
    assert result.terminal_value == pytest.approx(2224.0284, abs=1e-6)
    assert result.pv_terminal == pytest.approx(1634.727267, abs=1e-6)
    assert result.enterprise_value == pytest.approx(2038.294467, abs=1e-6)
    assert result.equity_value == pytest.approx(1988.294467, abs=1e-6)
    assert result.per_share == pytest.approx(198.829447, abs=1e-6)
    assert result.terminal_share == pytest.approx(1634.727267 / 2038.294467)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"fcf_base": -5.0}, "FCF base ≤ 0: el DCF no aplica"),
        ({"shares": 0.0}, "faltan las acciones diluidas"),
        ({"wacc": 0.02}, "el WACC debe ser mayor que el crecimiento terminal"),
        ({"years_high": 0, "years_fade": 0}, "la proyección necesita al menos un año"),
    ],
)
def test_dcf_no_aplica(change: dict[str, float], reason: str) -> None:
    bad = replace(BASE, **change)
    assert dcf_check(bad) == reason
    with pytest.raises(ValueError, match=reason):
        dcf(bad)


def test_wacc_y_capm() -> None:
    assert capm(0.04, 1.2, 0.05) == pytest.approx(0.10)
    # E = 80, D = 20: 0.8 × 10 % + 0.2 × 5 % × (1 − 21 %)
    assert wacc(equity=80, debt=20, cost_of_equity=0.10, cost_of_debt=0.05, tax_rate=0.21) == (
        pytest.approx(0.0879)
    )
    assert wacc(equity=0, debt=0, cost_of_equity=0.1, cost_of_debt=0.05, tax_rate=0.2) == 0.1


def test_sensibilidad() -> None:
    grid = sensitivity(BASE, [0.07, 0.08, 0.02], [0.01, 0.02])

    assert grid[1][1] == pytest.approx(dcf(BASE).per_share)
    assert grid[0][1] > grid[1][1]  # menor WACC, más valor
    assert grid[1][0] < grid[1][1]  # menor g, menos valor
    assert grid[2][1] is None  # WACC = g: no hay valor terminal
    assert grid[2][0] is not None


def test_dcf_inverso_recupera_el_crecimiento() -> None:
    price = dcf(replace(BASE, growth_high=0.07)).per_share

    assert implied_growth(BASE, price).value == pytest.approx(0.07, abs=1e-6)
    assert implied_growth(BASE, 1e9).na_reason == (
        "el precio implica un crecimiento mayor a 100 % anual"
    )
    assert implied_growth(BASE, 0.01).na_reason == (
        "el precio implica un crecimiento menor a −50 % anual"
    )
    assert implied_growth(replace(BASE, fcf_base=-1), 100).na_reason == (
        "FCF base ≤ 0: el DCF no aplica"
    )


def test_graham_y_ddm() -> None:
    assert graham_number(6, 40).value == pytest.approx(73.484692)
    assert graham_number(-1, 40).na_reason == "EPS ≤ 0"
    assert graham_number(6, -2).na_reason == "valor en libros ≤ 0"
    assert ddm(2, 0.03, 0.09).value == pytest.approx(34.333333)
    assert ddm(0, 0.03, 0.09).na_reason == "no paga dividendos"
    assert ddm(2, 0.09, 0.09).na_reason == "el costo del capital debe ser mayor que g"


def test_estadisticas_de_multiplos_y_precio_implicito() -> None:
    stats = multiple_stats([10, 12, None, 14, 20, 16])

    assert stats.count == 5
    assert stats.mean == pytest.approx(14.4)
    assert stats.median == 14
    assert (stats.p25, stats.p75) == (12, 16)
    assert multiple_stats([10, None, 12]).median is None  # menos de 4 puntos

    kwargs = {"eps": 5.0, "fcf": 200.0, "ebitda": 300.0, "net_debt": 100.0, "shares": 20.0}
    assert implied_price("pe", 14, **kwargs) == 70
    assert implied_price("p_fcf", 10, **kwargs) == 100
    assert implied_price("ev_ebitda", 8, **kwargs) == (8 * 300 - 100) / 20
    assert implied_price("pe", 14, **{**kwargs, "eps": -1.0}) is None
    assert implied_price("pe", None, **kwargs) is None
