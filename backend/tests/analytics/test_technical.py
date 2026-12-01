import numpy as np
import pandas as pd
import pytest
import talib

from app.analytics import technical as ta


def series(values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.bdate_range("2024-01-01", periods=len(values)), dtype=float)


@pytest.fixture(scope="module")
def ohlcv() -> pd.DataFrame:
    """Caminata aleatoria reproducible de 3 000 días con OHLCV coherente."""
    rng = np.random.default_rng(15)
    n = 3_000
    close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, n)))
    open_ = close * (1 + rng.normal(0, 0.004, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.006, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.006, n)))
    volume = rng.integers(1_000_000, 5_000_000, n).astype(float)
    idx = pd.bdate_range("2014-01-01", periods=n)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx
    )


def assert_matches(ours: pd.Series, reference: np.ndarray, warmup: int) -> None:
    """Coincidencia con TA-Lib dentro de 1e-6 después del calentamiento (PLAN.md 5.4)."""
    np.testing.assert_allclose(ours.to_numpy()[warmup:], reference[warmup:], rtol=0, atol=1e-6)


# --- Casos calculados a mano -------------------------------------------------------------


def test_sma_simple() -> None:
    out = ta.sma(series([1, 2, 3, 4, 5]), 3)
    assert out.isna().tolist() == [True, True, False, False, False]
    assert out.iloc[2:].tolist() == [2.0, 3.0, 4.0]


def test_ema_arranca_con_la_media_simple() -> None:
    # α = 2/(3+1) = 0.5; semilla = media(1, 2, 3) = 2; luego 0.5·4 + 0.5·2 = 3, 0.5·5 + 0.5·3 = 4
    out = ta.ema(series([1, 2, 3, 4, 5]), 3)
    assert out.iloc[:2].isna().all()
    assert out.iloc[2:].tolist() == [2.0, 3.0, 4.0]


def test_rsi_solo_subidas_es_100() -> None:
    out = ta.rsi(series([float(i) for i in range(1, 30)]), 14)
    assert out.iloc[:14].isna().all()
    assert out.iloc[14:].eq(100.0).all()


def test_rsi_sin_movimiento_es_neutral() -> None:
    out = ta.rsi(series([10.0] * 30), 14)
    assert out.iloc[14:].eq(50.0).all()


def test_bollinger_en_serie_constante_colapsa() -> None:
    bb = ta.bollinger(series([10.0] * 25), 20, 2)
    assert bb.upper.iloc[-1] == bb.middle.iloc[-1] == bb.lower.iloc[-1] == 10.0


def test_obv_acumula_segun_direccion() -> None:
    close = series([10, 11, 10.5, 10.5, 12])
    volume = series([100, 200, 300, 400, 500])
    # 100 → +200 → −300 → sin cambio → +500
    assert ta.obv(close, volume).tolist() == [100, 300, 0, 0, 500]


def test_estocastico_con_rango_plano_es_nan() -> None:
    flat = series([5.0] * 20)
    st = ta.stochastic(flat, flat, flat, 14, 3)
    assert st.k.isna().all()


def test_volumen_relativo_contra_los_20_dias_previos() -> None:
    volume = series([100.0] * 20 + [250.0])
    assert ta.relative_volume(volume, 20).iloc[-1] == pytest.approx(2.5)


def test_historia_corta_deja_todo_en_nan() -> None:
    # SMA 200 con 150 días → N/A (PLAN.md 5.5)
    short = series([float(i) for i in range(150)])
    assert ta.sma(short, 200).isna().all()
    assert ta.ema(short, 200).isna().all()


def test_ajuste_de_ohlc_por_dividendos() -> None:
    raw = pd.DataFrame(
        {
            "open": [10.0],
            "high": [12.0],
            "low": [9.0],
            "close": [11.0],
            "adj_close": [5.5],
            "volume": [100],
        }
    )
    adj = ta.adjust_ohlc(raw)
    assert adj.iloc[0][["open", "high", "low", "close"]].tolist() == [5.0, 6.0, 4.5, 5.5]


def test_rango_52_semanas() -> None:
    close = series([10.0, 20.0, 15.0])
    r = ta.range_52w(close, close, close)
    assert (r.high, r.low) == (20.0, 10.0)
    assert r.pct_from_high == pytest.approx(-0.25)
    assert r.pct_from_low == pytest.approx(0.5)


def test_fuerza_relativa_en_base_100() -> None:
    rs = ta.relative_strength(series([10, 12, 15]), series([100, 100, 120]))
    assert rs.tolist() == pytest.approx([100.0, 120.0, 125.0])


# --- Referencia contra TA-Lib ------------------------------------------------------------


@pytest.mark.parametrize("n", [20, 50, 200])
def test_sma_vs_talib(ohlcv: pd.DataFrame, n: int) -> None:
    assert_matches(ta.sma(ohlcv["close"], n), talib.SMA(ohlcv["close"].to_numpy(), n), n - 1)


@pytest.mark.parametrize("n", [12, 26])
def test_ema_vs_talib(ohlcv: pd.DataFrame, n: int) -> None:
    assert_matches(ta.ema(ohlcv["close"], n), talib.EMA(ohlcv["close"].to_numpy(), n), n - 1)


def test_macd_vs_talib(ohlcv: pd.DataFrame) -> None:
    ref_macd, ref_signal, ref_hist = talib.MACD(ohlcv["close"].to_numpy(), 12, 26, 9)
    m = ta.macd(ohlcv["close"])
    warmup = 400  # TA-Lib alinea la semilla de la EMA rápida con la lenta; converge después
    assert_matches(m.macd, ref_macd, warmup)
    assert_matches(m.signal, ref_signal, warmup)
    assert_matches(m.histogram, ref_hist, warmup)


def test_rsi_vs_talib(ohlcv: pd.DataFrame) -> None:
    assert_matches(ta.rsi(ohlcv["close"]), talib.RSI(ohlcv["close"].to_numpy(), 14), 14)


def test_estocastico_vs_talib(ohlcv: pd.DataFrame) -> None:
    ref_k, ref_d = talib.STOCHF(
        ohlcv["high"].to_numpy(),
        ohlcv["low"].to_numpy(),
        ohlcv["close"].to_numpy(),
        fastk_period=14,
        fastd_period=3,
        fastd_matype=0,
    )
    st = ta.stochastic(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    assert_matches(st.k, ref_k, 15)
    assert_matches(st.d, ref_d, 15)


def test_adx_vs_talib(ohlcv: pd.DataFrame) -> None:
    h, lo, c = (ohlcv[k].to_numpy() for k in ("high", "low", "close"))
    a = ta.adx(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    warmup = 600  # doble suavizado de Wilder con semillas distintas; converge después
    assert_matches(a.adx, talib.ADX(h, lo, c, 14), warmup)
    assert_matches(a.plus_di, talib.PLUS_DI(h, lo, c, 14), warmup)
    assert_matches(a.minus_di, talib.MINUS_DI(h, lo, c, 14), warmup)


def test_bollinger_vs_talib(ohlcv: pd.DataFrame) -> None:
    upper, middle, lower = talib.BBANDS(ohlcv["close"].to_numpy(), 20, 2.0, 2.0, 0)
    bb = ta.bollinger(ohlcv["close"])
    assert_matches(bb.upper, upper, 19)
    assert_matches(bb.middle, middle, 19)
    assert_matches(bb.lower, lower, 19)


def test_atr_vs_talib(ohlcv: pd.DataFrame) -> None:
    h, lo, c = (ohlcv[k].to_numpy() for k in ("high", "low", "close"))
    assert_matches(ta.atr(ohlcv["high"], ohlcv["low"], ohlcv["close"]), talib.ATR(h, lo, c, 14), 14)


def test_obv_vs_talib(ohlcv: pd.DataFrame) -> None:
    ref = talib.OBV(ohlcv["close"].to_numpy(), ohlcv["volume"].to_numpy())
    assert_matches(ta.obv(ohlcv["close"], ohlcv["volume"]), ref, 0)


# --- Resumen de señales ------------------------------------------------------------------


def test_resumen_de_senales_en_tendencia_alcista() -> None:
    idx = pd.bdate_range("2020-01-01", periods=300)
    close = pd.Series(np.linspace(50, 150, 300), index=idx)
    frame = pd.DataFrame({"close": close, "high": close * 1.01, "low": close * 0.99})

    rows = {row.indicator: row for row in ta.signal_summary(frame)}

    assert rows["Precio vs SMA 200"].signal == "alcista"
    assert rows["SMA 50 vs SMA 200"].signal == "alcista"
    assert rows["RSI (14)"].signal == "bajista"  # subida constante → sobrecompra
    assert ta.signal_counts(list(rows.values()))["alcista"] >= 2


def test_resumen_de_senales_con_historia_corta() -> None:
    close = series([10.0, 11.0, 12.0])
    frame = pd.DataFrame({"close": close, "high": close, "low": close})

    rows = ta.signal_summary(frame)

    assert all(row.signal == "neutral" and row.value is None for row in rows)


# --- Niveles (2.8) --------------------------------------------------------------------------


def _zigzag() -> tuple[pd.Series, pd.Series, pd.Series]:
    """Oscila entre 90 y 110 tres veces y termina en 100: soporte ~90, resistencia ~110."""
    import numpy as np

    path: list[float] = []
    for _ in range(3):
        path += list(np.linspace(90, 110, 15)) + list(np.linspace(110, 90, 15))
    path += list(np.linspace(90, 100, 8))
    close = pd.Series(path, index=pd.bdate_range("2024-01-01", periods=len(path)))
    return close + 0.5, close - 0.5, close


def test_soportes_y_resistencias_de_un_rango() -> None:
    from app.analytics.technical import support_resistance

    high, low, close = _zigzag()

    levels = support_resistance(high, low, close)

    supports = [lv for lv in levels if lv.kind == "soporte"]
    resistances = [lv for lv in levels if lv.kind == "resistencia"]
    assert len(supports) == 1
    assert supports[0].price == pytest.approx(89.5, abs=0.5)
    assert supports[0].touches >= 3
    assert resistances[0].price == pytest.approx(110.5, abs=0.5)
    assert [lv.price for lv in levels] == sorted(lv.price for lv in levels)


def test_sin_pivotes_no_hay_niveles() -> None:
    from app.analytics.technical import support_resistance, swing_points

    close = pd.Series([100.0, 101.0, 102.0], index=pd.bdate_range("2024-01-01", periods=3))
    assert swing_points(close, close) == []
    assert support_resistance(close, close, close) == []


def test_fibonacci_segun_la_tendencia() -> None:
    from app.analytics.technical import fibonacci

    index = pd.bdate_range("2024-01-01", periods=3)
    up = fibonacci(
        pd.Series([60.0, 80.0, 200.0], index=index), pd.Series([50.0, 70.0, 190.0], index=index)
    )
    assert up is not None
    assert (up.trend, up.low, up.high) == ("alcista", 50.0, 200.0)
    levels = dict(up.levels)
    assert levels[0.382] == pytest.approx(200 - 150 * 0.382)  # se devuelve 38.2 % del alza
    assert levels[1.0] == 50.0

    down = fibonacci(
        pd.Series([200.0, 80.0, 60.0], index=index), pd.Series([190.0, 70.0, 50.0], index=index)
    )
    assert down is not None
    assert down.trend == "bajista"
    assert dict(down.levels)[0.618] == pytest.approx(50 + 150 * 0.618)
    flat = pd.Series([10.0, 10.0, 10.0], index=index)
    assert fibonacci(flat, flat) is None
