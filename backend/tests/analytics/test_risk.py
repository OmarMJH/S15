import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.analytics import risk


def prices(values: list[float], start: str = "2024-01-01") -> pd.Series:
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def test_cagr_calculado_a_mano() -> None:
    assert risk.cagr(100.0, 121.0, 2) == pytest.approx(0.10)


@pytest.mark.parametrize(("start", "end", "years"), [(0.0, 10.0, 1), (10.0, -5.0, 1), (10, 20, 0)])
def test_cagr_no_aplica(start: float, end: float, years: float) -> None:
    assert risk.cagr(start, end, years) is None


def test_volatilidad_anualizada() -> None:
    rets = pd.Series([0.01, -0.01] * 50)
    expected = float(np.std(rets.to_numpy(), ddof=1)) * math.sqrt(252)
    assert risk.annualized_volatility(rets) == pytest.approx(expected)


def test_rendimientos_por_periodo() -> None:
    idx = pd.bdate_range("2023-01-02", "2024-12-31")
    p = pd.Series(np.linspace(100, 200, len(idx)), index=idx)

    out = risk.period_returns(p)

    assert out["1D"] == pytest.approx(p.iloc[-1] / p.iloc[-2] - 1)
    one_month_base = p.loc[: pd.Timestamp("2024-11-30")].iloc[-1]
    assert out["1M"] == pytest.approx(p.iloc[-1] / one_month_base - 1)
    ytd_base = p.loc[: pd.Timestamp("2023-12-31")].iloc[-1]
    assert out["YTD"] == pytest.approx(p.iloc[-1] / ytd_base - 1)
    assert out["3A"] is None  # historia de 2 años → N/A
    assert out["10A"] is None


def test_beta_exacta_con_rendimientos_proporcionales() -> None:
    rng = np.random.default_rng(1)
    rm = pd.Series(rng.normal(0, 0.01, 300), index=pd.bdate_range("2023-01-02", periods=300))
    market = 100 * (1 + rm).cumprod()
    stock = 50 * (1 + 2 * rm).cumprod()

    assert risk.beta(stock, market, freq="D", min_observations=50) == pytest.approx(2.0)


def test_beta_semanal_requiere_dos_anios() -> None:
    p = prices([100 + i for i in range(200)])
    assert risk.beta(p, p) is None  # < 104 semanas


def test_sharpe_y_sortino_calculados_a_mano() -> None:
    rets = pd.Series([0.01, -0.005, 0.02, 0.0, -0.01])
    mean, std = rets.mean(), rets.std(ddof=1)
    downside = math.sqrt(np.mean(np.minimum(rets.to_numpy(), 0) ** 2))

    assert risk.sharpe(rets) == pytest.approx(mean / std * math.sqrt(252))
    assert risk.sortino(rets) == pytest.approx(mean / downside * math.sqrt(252))


def test_sharpe_descuenta_la_tasa_libre_de_riesgo() -> None:
    rets = pd.Series([0.01, -0.005, 0.02, 0.0, -0.01])
    rf = 0.001
    excess = rets - rf
    assert risk.sharpe(rets, rf) == pytest.approx(
        excess.mean() / excess.std(ddof=1) * math.sqrt(252)
    )


def test_sharpe_sin_variacion_es_na() -> None:
    assert risk.sharpe(pd.Series([0.01] * 10)) is None


def test_sortino_sin_caidas_es_na() -> None:
    assert risk.sortino(pd.Series([0.01, 0.02, 0.0])) is None


def test_maximo_drawdown_con_recuperacion() -> None:
    p = prices([100, 120, 90, 95, 125, 110])

    dd = risk.max_drawdown(p)

    assert dd is not None
    assert dd.value == pytest.approx(90 / 120 - 1)
    assert (dd.peak, dd.trough, dd.recovery) == (
        date(2024, 1, 2),
        date(2024, 1, 3),
        date(2024, 1, 5),
    )
    assert dd.duration_days == 1
    assert dd.recovery_days == 2


def test_maximo_drawdown_sin_recuperar() -> None:
    dd = risk.max_drawdown(prices([100, 80, 90]))
    assert dd is not None
    assert dd.recovery is None
    assert dd.recovery_days is None


def test_var_y_cvar_historicos() -> None:
    rets = pd.Series(np.arange(-50, 50) / 1000.0)  # -5 % … +4.9 %

    var = risk.value_at_risk(rets, 0.95)
    cvar = risk.conditional_value_at_risk(rets, 0.95)

    assert var == pytest.approx(np.quantile(rets, 0.05))
    assert cvar == pytest.approx(rets[rets <= var].mean())
    assert cvar is not None
    assert var is not None
    assert cvar <= var


def test_correlacion_perfecta() -> None:
    a = pd.Series([0.01, -0.02, 0.03, 0.0])
    assert risk.correlation(a, a * 3) == pytest.approx(1.0)


def test_alfa_de_jensen() -> None:
    # 12 % − [4 % + 1.5 · (10 % − 4 %)] = −1 %
    assert risk.jensen_alpha(0.12, 0.10, 0.04, 1.5) == pytest.approx(-0.01)
    assert risk.jensen_alpha(None, 0.10, 0.04, 1.5) is None


def test_tasa_libre_de_riesgo_diaria_se_arrastra() -> None:
    idx = pd.bdate_range("2024-01-01", periods=5)
    rate = pd.Series([5.04, 2.52], index=[pd.Timestamp("2023-12-29"), pd.Timestamp("2024-01-03")])

    rf = risk.daily_risk_free(rate, idx)

    assert rf.iloc[0] == pytest.approx(5.04 / 100 / 252)  # arrastra el dato del 29-dic
    assert rf.iloc[-1] == pytest.approx(2.52 / 100 / 252)


def test_tabla_de_rendimientos_mensuales() -> None:
    idx = pd.bdate_range("2023-01-02", "2024-03-29")
    p = pd.Series(np.linspace(100, 130, len(idx)), index=idx)

    table = risk.monthly_returns(p)

    assert list(table.index) == [2023, 2024]
    assert table.loc[2024, 3] == pytest.approx(
        p.loc["2024-03"].iloc[-1] / p.loc["2024-02"].iloc[-1] - 1
    )
    assert pd.isna(table.loc[2024, 12])


def test_series_moviles_tienen_calentamiento() -> None:
    rets = pd.Series(np.random.default_rng(3).normal(0, 0.01, 100))
    assert risk.rolling_volatility(rets, 63).iloc[:62].isna().all()
    assert risk.rolling_volatility(rets, 63).iloc[62:].notna().all()
    assert risk.rolling_beta(rets, rets, 63).iloc[-1] == pytest.approx(1.0)
    assert risk.rolling_sharpe(rets, 63).iloc[62:].notna().all()


def test_cagr_de_precios_por_anios() -> None:
    idx = pd.bdate_range("2019-01-01", "2024-01-01")
    p = pd.Series(np.linspace(100, 200, len(idx)), index=idx)

    base = p.loc[: idx[-1] - pd.DateOffset(years=3)].iloc[-1]
    assert risk.price_cagr(p, 3) == pytest.approx((p.iloc[-1] / base) ** (1 / 3) - 1)
    assert risk.price_cagr(p, 10) is None  # más años que la historia
    assert risk.price_cagr(pd.Series(dtype=float), 1) is None


def test_rendimiento_anualizado() -> None:
    rets = pd.Series([0.001] * 252)
    assert risk.annualized_return(rets) == pytest.approx(1.001**252 - 1)
    assert risk.annualized_return(pd.Series(dtype=float)) is None
    assert risk.annualized_return(pd.Series([-1.0, 0.1])) is None  # pérdida total


def test_series_vacias_o_cortas_dan_na() -> None:
    empty = pd.Series(dtype=float)
    assert risk.period_returns(empty)["1A"] is None
    assert risk.period_returns(empty)["YTD"] is None
    assert risk.annualized_volatility(pd.Series([0.01])) is None
    assert risk.value_at_risk(empty) is None
    assert risk.conditional_value_at_risk(empty) is None
    assert risk.correlation(pd.Series([0.1, 0.2]), pd.Series([0.1, 0.2])) is None
    assert risk.max_drawdown(prices([100.0])) is None
    assert risk.monthly_returns(empty).empty
    assert risk.beta(empty, empty) is None
    assert risk.sharpe(pd.Series([0.01])) is None
    assert risk.sortino(pd.Series([0.01])) is None


def test_beta_con_mercado_sin_variacion_es_na() -> None:
    flat = prices([100.0] * 300)
    moving = prices([100.0 + i for i in range(300)])
    assert risk.beta(moving, flat, freq="D", min_observations=10) is None


def test_tasa_libre_de_riesgo_constante() -> None:
    idx = pd.bdate_range("2024-01-01", periods=3)
    assert risk.daily_risk_free(4.2, idx).tolist() == pytest.approx([4.2 / 100 / 252] * 3)


def test_rendimientos_diarios() -> None:
    assert risk.daily_returns(prices([100.0, 110.0, 99.0])).tolist() == pytest.approx([0.1, -0.1])
