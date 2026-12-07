"""Motor de backtesting (3.3): resultados calculados a mano y contra un cálculo vectorizado."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.analytics import backtest as bt
from app.analytics import risk

DAYS = pd.bdate_range("2024-01-01", periods=4)


def frame(**columns: list[float]) -> pd.DataFrame:
    return pd.DataFrame(columns, index=DAYS[: len(next(iter(columns.values())))])


def test_compra_en_la_apertura_siguiente_y_descuenta_el_costo() -> None:
    opens = frame(A=[10.0, 11.0, 12.0, 13.0])
    closes = frame(A=[10.5, 11.5, 12.5, 13.5])

    sim = bt.simulate(opens, closes, {DAYS[0]: {"A": 1.0}}, capital=1000, cost=0.01)

    invested = 1000 / 1.01  # el costo sale del mismo monto: n + 0.01·n = 1000
    assert sim.costs == pytest.approx(1000 - invested)
    assert sim.equity.tolist() == pytest.approx(
        [1000, invested * 11.5 / 11, invested * 12.5 / 11, invested * 13.5 / 11]
    )
    assert sim.invested.tolist() == pytest.approx([0, 1, 1, 1])
    (trade,) = sim.trades
    assert (trade.ticker, trade.entry_date, trade.entry_price) == ("A", DAYS[1].date(), 11.0)
    assert (trade.exit_date, trade.exit_price, trade.sessions) == (None, 13.5, 2)  # abierta
    assert trade.return_ == pytest.approx(13.5 / 11 - 1)


def test_el_efectivo_rinde_la_tasa_diaria() -> None:
    closes = frame(A=[10.0, 10.0, 10.0, 10.0])
    rate = pd.Series(0.001, index=DAYS)

    sim = bt.simulate(closes, closes, {}, capital=1000, cash_rate=rate)

    assert sim.equity.tolist() == pytest.approx([1000 * 1.001**i for i in range(4)])
    assert sim.trades == []


def test_rebalanceo_vende_lo_que_ya_no_esta_y_corta_su_operacion() -> None:
    opens = frame(A=[10.0, 10.0, 10.0, 10.0], B=[20.0, 20.0, 23.0, 25.0])
    closes = frame(A=[10.0, 10.0, 10.0, 10.0], B=[20.0, 22.0, 24.0, 26.0])
    targets = {DAYS[0]: {"A": 0.5, "B": 0.5}, DAYS[2]: {"A": 1.0}}

    sim = bt.simulate(opens, closes, targets, capital=100)

    # D1: 5 de A y 2.5 de B. D3 (apertura): 5·10 + 2.5·25 = 112.5, todo a A.
    assert sim.equity.tolist() == pytest.approx([100, 105, 110, 112.5])
    a, b = sim.trades
    assert (b.ticker, b.entry_price, b.exit_date, b.exit_price, b.sessions) == (
        "B",
        20.0,
        DAYS[3].date(),
        25.0,
        2,
    )
    assert b.return_ == pytest.approx(0.25)
    assert (a.ticker, a.exit_date) == ("A", None)  # el rebalanceo no corta la de A


def test_costo_de_un_rebalanceo_parcial() -> None:
    # 60 en A y 40 en efectivo hacia 50/50 con B: se opera |0.5n − 60| + 0.5n = 60.
    net = bt._solve_net_value(100, {"A": 60.0}, {"A": 0.5, "B": 0.5}, 0.01)
    assert net == pytest.approx(99.4)


def test_sin_precio_no_se_compra_y_el_peso_queda_en_efectivo() -> None:
    opens = frame(A=[10.0, 10.0, 10.0, 10.0], B=[np.nan, np.nan, np.nan, np.nan])
    closes = opens.copy()

    sim = bt.simulate(opens, closes, {DAYS[0]: {"A": 0.5, "B": 0.5}}, capital=100)

    assert sim.equity.iloc[-1] == pytest.approx(100)
    assert sim.invested.iloc[-1] == pytest.approx(0.5)
    assert [t.ticker for t in sim.trades] == ["A"]


def test_coincide_con_un_calculo_vectorizado() -> None:
    rng = np.random.default_rng(7)
    days = pd.bdate_range("2020-01-01", periods=300)
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 300))), index=days)
    open_ = close.shift(1) * np.exp(rng.normal(0, 0.01, 300))
    open_.iloc[0] = close.iloc[0]
    signal = pd.Series(rng.random(300) > 0.5, index=days)
    changes = signal.ne(signal.shift())
    targets = {ts: ({"X": 1.0} if signal[ts] else {}) for ts in days[changes]}

    sim = bt.simulate(open_.to_frame("X"), close.to_frame("X"), targets, capital=1.0)

    # Posición de la noche = la señal de anteayer; la del día = la señal de ayer (ya ejecutada).
    held = signal.shift(1, fill_value=False).astype(float)
    overnight = 1 + held.shift(1, fill_value=0.0) * (open_ / close.shift(1) - 1)
    intraday = 1 + held * (close / open_ - 1)
    expected = (overnight.fillna(1) * intraday).cumprod()
    assert sim.equity.to_numpy() == pytest.approx(expected.to_numpy(), rel=1e-9)


def test_apertura_ajustada_por_dividendos() -> None:
    prices = pd.DataFrame(
        {"open": [10.0, np.nan], "close": [10.0, 12.0], "adj_close": [9.0, 12.0]}, index=DAYS[:2]
    )
    assert bt.adjusted_open(prices).tolist() == pytest.approx([9.0, 12.0])


def test_fines_de_periodo() -> None:
    days = pd.bdate_range("2024-01-01", "2024-12-31")
    assert bt.period_ends(days, "month")[:3] == [
        pd.Timestamp("2024-01-31"),
        pd.Timestamp("2024-02-29"),
        pd.Timestamp("2024-03-29"),
    ]
    assert bt.period_ends(days, "quarter") == [
        pd.Timestamp(d) for d in ("2024-03-29", "2024-06-28", "2024-09-30", "2024-12-31")
    ]
    assert bt.period_ends(days, "year") == [pd.Timestamp("2024-12-31")]
    assert bt.period_ends(pd.DatetimeIndex([]), "month") == []


def test_metricas_de_la_curva() -> None:
    days = pd.DatetimeIndex(["2020-01-01", "2020-06-01", "2021-01-01", "2022-01-01"])
    equity = pd.Series([100.0, 120.0, 90.0, 200.0], index=days)

    perf = bt.performance(equity, 0.0)

    years = (days[-1] - days[0]).days / 365.25
    assert perf.final_value == 200
    assert perf.total_return == pytest.approx(1.0)
    assert perf.cagr == pytest.approx(2 ** (1 / years) - 1)
    assert perf.max_drawdown is not None
    assert perf.max_drawdown.value == pytest.approx(-0.25)
    assert perf.max_drawdown.peak == date(2020, 6, 1)
    returns = risk.daily_returns(equity)
    assert perf.volatility == pytest.approx(risk.annualized_volatility(returns))
    assert perf.sharpe == pytest.approx(risk.sharpe(returns, 0.0))


def test_estadisticas_de_operaciones() -> None:
    opens = frame(A=[10.0, 10.0, 12.0, 9.0], B=[5.0, 5.0, 4.0, 4.0])
    closes = opens.copy()
    targets = {DAYS[0]: {"A": 0.5, "B": 0.5}, DAYS[1]: {"A": 1.0}, DAYS[2]: {}}

    stats = bt.trade_stats(bt.simulate(opens, closes, targets, capital=100))

    # B: 5 → 4 (−20 %); A: 10 → 9 (−10 %). Ambas cerradas.
    assert (stats.trades, stats.closed) == (2, 2)
    assert stats.win_rate == 0
    assert stats.average == pytest.approx(-0.15)
    assert (stats.best, stats.worst) == (pytest.approx(-0.1), pytest.approx(-0.2))
    assert stats.exposure == pytest.approx(0.5)  # invertida al cierre de D1 y D2
