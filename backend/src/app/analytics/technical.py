"""Indicadores técnicos (PLAN.md 1.4).

Todas las funciones reciben series de pandas indexadas por fecha y devuelven series alineadas.
Durante el periodo de calentamiento el valor es NaN; si la historia es más corta que la ventana,
toda la serie queda en NaN (PLAN.md 5.5).

Las medias exponenciales y de Wilder arrancan con la media simple de los primeros `n` valores,
como TA-Lib, contra el que se validan (PLAN.md 5.2).
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd

Signal = Literal["alcista", "bajista", "neutral"]


# --- Preparación -------------------------------------------------------------------------


def adjust_ohlc(prices: pd.DataFrame) -> pd.DataFrame:
    """Ajusta open/high/low por dividendos con el factor `adj_close / close`.

    Espera columnas open, high, low, close, adj_close y volume. Devuelve open/high/low/close
    en la base de `adj_close` (para rendimientos e indicadores, PLAN.md 1.2).
    """
    factor = prices["adj_close"] / prices["close"]
    return pd.DataFrame(
        {
            "open": prices["open"] * factor,
            "high": prices["high"] * factor,
            "low": prices["low"] * factor,
            "close": prices["adj_close"],
            "volume": prices["volume"],
        },
        index=prices.index,
    )


def _seeded_ewm(values: pd.Series, n: int, alpha: float) -> pd.Series:
    """Media exponencial con semilla = media simple de los primeros `n` valores válidos."""
    out = pd.Series(np.nan, index=values.index, dtype="float64")
    valid = values.dropna()
    if len(valid) < n:
        return out
    seeded = valid.iloc[n - 1 :].copy()
    seeded.iloc[0] = valid.iloc[:n].mean()
    out.loc[seeded.index] = seeded.ewm(alpha=alpha, adjust=False).mean()
    return out


# --- Tendencia ---------------------------------------------------------------------------


def sma(close: pd.Series, n: int) -> pd.Series:
    return close.rolling(n, min_periods=n).mean()


def ema(close: pd.Series, n: int) -> pd.Series:
    """Media exponencial con `α = 2 / (n + 1)`."""
    return _seeded_ewm(close, n, 2.0 / (n + 1))


@dataclass(frozen=True)
class Macd:
    macd: pd.Series
    signal: pd.Series
    histogram: pd.Series


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> Macd:
    line = ema(close, fast) - ema(close, slow)
    signal_line = ema(line, signal)
    return Macd(macd=line, signal=signal_line, histogram=line - signal_line)


# --- Momentum ----------------------------------------------------------------------------


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI con suavizado de Wilder (`α = 1 / n`)."""
    delta = close.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = _seeded_ewm(gains.iloc[1:], n, 1.0 / n).reindex(close.index)
    avg_loss = _seeded_ewm(losses.iloc[1:], n, 1.0 / n).reindex(close.index)
    total = avg_gain + avg_loss
    # 100 · ganancia / (ganancia + pérdida) equivale a 100 − 100 / (1 + RS) y evita dividir
    # entre cero cuando no hubo pérdidas.
    return (100.0 * avg_gain / total).where(total > 0, 50.0).where(total.notna())


@dataclass(frozen=True)
class Stochastic:
    k: pd.Series
    d: pd.Series


def stochastic(
    high: pd.Series, low: pd.Series, close: pd.Series, k: int = 14, d: int = 3
) -> Stochastic:
    """Estocástico rápido: `%K = (C − mín_k) / (máx_k − mín_k) × 100`, `%D = SMA_d(%K)`."""
    lowest = low.rolling(k, min_periods=k).min()
    highest = high.rolling(k, min_periods=k).max()
    span = (highest - lowest).replace(0.0, np.nan)
    pct_k = 100.0 * (close - lowest) / span
    return Stochastic(k=pct_k, d=pct_k.rolling(d, min_periods=d).mean())


# --- Fuerza de tendencia y volatilidad ---------------------------------------------------


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev_close = close.shift(1)
    ranges = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1, skipna=False)
    ranges.iloc[0] = np.nan  # sin cierre previo no hay rango verdadero
    return ranges


def atr(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    """Average True Range con suavizado de Wilder."""
    return _seeded_ewm(true_range(high, low, close), n, 1.0 / n)


@dataclass(frozen=True)
class Adx:
    adx: pd.Series
    plus_di: pd.Series
    minus_di: pd.Series


def adx(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> Adx:
    up = high.diff()
    down = -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    plus_dm.iloc[0] = minus_dm.iloc[0] = np.nan

    tr_smooth = _seeded_ewm(true_range(high, low, close), n, 1.0 / n)
    plus_di = 100.0 * _seeded_ewm(plus_dm, n, 1.0 / n) / tr_smooth
    minus_di = 100.0 * _seeded_ewm(minus_dm, n, 1.0 / n) / tr_smooth
    di_sum = (plus_di + minus_di).replace(0.0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / di_sum
    return Adx(adx=_seeded_ewm(dx, n, 1.0 / n), plus_di=plus_di, minus_di=minus_di)


@dataclass(frozen=True)
class Bollinger:
    middle: pd.Series
    upper: pd.Series
    lower: pd.Series


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> Bollinger:
    """Bandas `SMA_n ± k·σ_n` con desviación poblacional, como en la definición original."""
    middle = sma(close, n)
    std = close.rolling(n, min_periods=n).std(ddof=0)
    return Bollinger(middle=middle, upper=middle + k * std, lower=middle - k * std)


# --- Volumen -----------------------------------------------------------------------------


def relative_volume(volume: pd.Series, n: int = 20) -> pd.Series:
    """`RVOL = volumen del día / promedio de los n días anteriores`."""
    avg = volume.shift(1).rolling(n, min_periods=n).mean()
    return volume / avg.replace(0.0, np.nan)


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    """On-Balance Volume. Arranca en el volumen del primer día, como TA-Lib."""
    direction: pd.Series = np.sign(close.diff()).fillna(0.0)
    signed = volume.astype("float64") * direction
    signed.iloc[0] = float(volume.iloc[0])
    return signed.cumsum()


# --- Niveles y comparativos --------------------------------------------------------------


@dataclass(frozen=True)
class Range52w:
    high: float | None
    low: float | None
    pct_from_high: float | None  # ≤ 0: distancia porcentual bajo el máximo
    pct_from_low: float | None  # ≥ 0: distancia porcentual sobre el mínimo


def range_52w(high: pd.Series, low: pd.Series, close: pd.Series, window: int = 252) -> Range52w:
    """Máximo y mínimo de las últimas 52 semanas y la posición del último cierre."""
    if len(close) == 0:
        return Range52w(None, None, None, None)
    hi = float(high.iloc[-window:].max())
    lo = float(low.iloc[-window:].min())
    last = float(close.iloc[-1])
    return Range52w(
        high=hi,
        low=lo,
        pct_from_high=(last / hi - 1.0) if hi > 0 else None,
        pct_from_low=(last / lo - 1.0) if lo > 0 else None,
    )


def relative_strength(price: pd.Series, benchmark: pd.Series) -> pd.Series:
    """`precio / benchmark` en base 100 al inicio del periodo común."""
    aligned = pd.concat([price, benchmark], axis=1, join="inner").dropna()
    if aligned.empty:
        return pd.Series(dtype="float64")
    ratio = aligned.iloc[:, 0] / aligned.iloc[:, 1]
    rebased: pd.Series = 100.0 * ratio / float(ratio.iloc[0])
    return rebased


# --- Resumen de señales ------------------------------------------------------------------


@dataclass(frozen=True)
class SignalRow:
    indicator: str
    value: float | None
    signal: Signal
    note: str


def _last(series: pd.Series) -> float | None:
    if series.empty or pd.isna(series.iloc[-1]):
        return None
    return float(series.iloc[-1])


def signal_summary(ohlcv: pd.DataFrame) -> list[SignalRow]:
    """Señal actual de cada indicador (tabla "Resumen de señales" de PLAN.md 1.4).

    Espera columnas high, low, close (ya ajustadas). Los indicadores sin historia suficiente
    salen como neutrales con valor nulo.
    """
    close, high, low = ohlcv["close"], ohlcv["high"], ohlcv["low"]
    price = _last(close)
    rows: list[SignalRow] = []

    sma200 = _last(sma(close, 200))
    if price is None or sma200 is None:
        rows.append(SignalRow("Precio vs SMA 200", None, "neutral", "historia insuficiente"))
    else:
        above = price > sma200
        rows.append(
            SignalRow(
                "Precio vs SMA 200",
                sma200,
                "alcista" if above else "bajista",
                "precio sobre la SMA 200" if above else "precio bajo la SMA 200",
            )
        )

    sma50 = _last(sma(close, 50))
    if sma50 is None or sma200 is None:
        rows.append(SignalRow("SMA 50 vs SMA 200", None, "neutral", "historia insuficiente"))
    else:
        golden = sma50 > sma200
        rows.append(
            SignalRow(
                "SMA 50 vs SMA 200",
                sma50,
                "alcista" if golden else "bajista",
                "SMA 50 sobre la SMA 200" if golden else "SMA 50 bajo la SMA 200",
            )
        )

    m = macd(close)
    macd_now, signal_now = _last(m.macd), _last(m.signal)
    if macd_now is None or signal_now is None:
        rows.append(SignalRow("MACD (12, 26, 9)", None, "neutral", "historia insuficiente"))
    else:
        rows.append(
            SignalRow(
                "MACD (12, 26, 9)",
                macd_now,
                "alcista" if macd_now > signal_now else "bajista",
                "MACD sobre su señal" if macd_now > signal_now else "MACD bajo su señal",
            )
        )

    rsi_now = _last(rsi(close))
    if rsi_now is None:
        rows.append(SignalRow("RSI (14)", None, "neutral", "historia insuficiente"))
    elif rsi_now > 70:
        rows.append(SignalRow("RSI (14)", rsi_now, "bajista", "sobrecompra (> 70)"))
    elif rsi_now < 30:
        rows.append(SignalRow("RSI (14)", rsi_now, "alcista", "sobreventa (< 30)"))
    else:
        rows.append(SignalRow("RSI (14)", rsi_now, "neutral", "entre 30 y 70"))

    stoch_now = _last(stochastic(high, low, close).k)
    if stoch_now is None:
        rows.append(SignalRow("Estocástico (14, 3)", None, "neutral", "historia insuficiente"))
    elif stoch_now > 80:
        rows.append(SignalRow("Estocástico (14, 3)", stoch_now, "bajista", "sobrecompra (> 80)"))
    elif stoch_now < 20:
        rows.append(SignalRow("Estocástico (14, 3)", stoch_now, "alcista", "sobreventa (< 20)"))
    else:
        rows.append(SignalRow("Estocástico (14, 3)", stoch_now, "neutral", "entre 20 y 80"))

    a = adx(high, low, close)
    adx_now, pdi, mdi = _last(a.adx), _last(a.plus_di), _last(a.minus_di)
    if adx_now is None or pdi is None or mdi is None:
        rows.append(SignalRow("ADX (14)", None, "neutral", "historia insuficiente"))
    elif adx_now < 25:
        rows.append(SignalRow("ADX (14)", adx_now, "neutral", "sin tendencia fuerte (< 25)"))
    else:
        rows.append(
            SignalRow(
                "ADX (14)",
                adx_now,
                "alcista" if pdi > mdi else "bajista",
                "tendencia fuerte al alza" if pdi > mdi else "tendencia fuerte a la baja",
            )
        )

    bb = bollinger(close)
    upper, lower = _last(bb.upper), _last(bb.lower)
    if price is None or upper is None or lower is None:
        rows.append(
            SignalRow("Bandas de Bollinger (20, 2)", None, "neutral", "historia insuficiente")
        )
    elif price > upper:
        rows.append(
            SignalRow("Bandas de Bollinger (20, 2)", price, "bajista", "sobre la banda superior")
        )
    elif price < lower:
        rows.append(
            SignalRow("Bandas de Bollinger (20, 2)", price, "alcista", "bajo la banda inferior")
        )
    else:
        rows.append(
            SignalRow("Bandas de Bollinger (20, 2)", price, "neutral", "dentro de las bandas")
        )

    return rows


def signal_counts(rows: list[SignalRow]) -> dict[Signal, int]:
    counts: dict[Signal, int] = {"alcista": 0, "bajista": 0, "neutral": 0}
    for row in rows:
        counts[row.signal] += 1
    return counts


# --- Niveles: soportes, resistencias y Fibonacci (fase 2, entregable 2.8) -----------------

FIB_RATIOS = (0.0, 0.236, 0.382, 0.5, 0.618, 1.0)


@dataclass(frozen=True)
class Level:
    price: float
    kind: Literal["soporte", "resistencia"]
    touches: int  # pivotes que caen en la zona
    last_touch: date


def swing_points(
    high: pd.Series, low: pd.Series, window: int = 5
) -> list[tuple[pd.Timestamp, float]]:
    """Pivotes confirmados: máximos (mínimos) que son el extremo de `window` barras a cada lado.

    Las últimas `window` barras no cuentan: todavía no se sabe si son un pivote.
    """
    points: list[tuple[pd.Timestamp, float]] = []
    size = 2 * window + 1
    if len(high) < size:
        return points
    roll_high = high.rolling(size, center=True).max()
    roll_low = low.rolling(size, center=True).min()
    index = pd.DatetimeIndex(high.index)
    for i in range(window, len(high) - window):
        h, lo = high.iloc[i], low.iloc[i]
        if pd.notna(h) and h == roll_high.iloc[i]:
            points.append((index[i], float(h)))
        if pd.notna(lo) and lo == roll_low.iloc[i]:
            points.append((index[i], float(lo)))
    return points


def support_resistance(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    *,
    window: int = 5,
    per_side: int = 3,
) -> list[Level]:
    """Zonas donde el precio dio la vuelta varias veces, las más cercanas al precio actual.

    Los pivotes se agrupan si están a menos de medio ATR(14) entre sí (o 1.5 % del precio si
    no hay ATR); el nivel es el promedio del grupo. Abajo del cierre es soporte; arriba,
    resistencia. Se prefieren las zonas con 2 o más toques.
    """
    points = swing_points(high, low, window)
    if not points or close.dropna().empty:
        return []
    price = float(close.dropna().iloc[-1])
    atr_now = atr(high, low, close).dropna()
    tolerance = float(atr_now.iloc[-1]) * 0.5 if not atr_now.empty else price * 0.015
    tolerance = max(tolerance, price * 0.002)

    clusters: list[list[tuple[pd.Timestamp, float]]] = []
    for point in sorted(points, key=lambda p: p[1]):
        if clusters and point[1] - clusters[-1][-1][1] <= tolerance:
            clusters[-1].append(point)
        else:
            clusters.append([point])
    levels = []
    for group in clusters:
        level = sum(p for _, p in group) / len(group)
        levels.append(
            Level(
                price=level,
                kind="soporte" if level < price else "resistencia",
                touches=len(group),
                last_touch=max(t for t, _ in group).date(),
            )
        )

    def pick(side: list[Level]) -> list[Level]:
        strong = [lv for lv in side if lv.touches >= 2] or side
        return sorted(strong, key=lambda lv: abs(lv.price - price))[:per_side]

    supports = pick([lv for lv in levels if lv.kind == "soporte"])
    resistances = pick([lv for lv in levels if lv.kind == "resistencia"])
    return sorted([*supports, *resistances], key=lambda lv: lv.price)


@dataclass(frozen=True)
class Fibonacci:
    high: float
    high_date: date
    low: float
    low_date: date
    trend: Literal["alcista", "bajista"]  # alcista: el máximo llegó después del mínimo
    levels: list[tuple[float, float]]  # (razón, precio)


def fibonacci(high: pd.Series, low: pd.Series) -> Fibonacci | None:
    """Retrocesos de 23.6, 38.2, 50 y 61.8 % entre el máximo y el mínimo del rango.

    En tendencia alcista (el máximo es posterior al mínimo) se miden desde el máximo hacia
    abajo: 38.2 % es cuánto del alza se devolvería. En bajista, desde el mínimo hacia arriba.
    """
    high, low = high.dropna(), low.dropna()
    if high.empty or low.empty:
        return None
    hi_pos, lo_pos = int(np.argmax(high.to_numpy())), int(np.argmin(low.to_numpy()))
    hi_ts = pd.DatetimeIndex(high.index)[hi_pos]
    lo_ts = pd.DatetimeIndex(low.index)[lo_pos]
    hi, lo = float(high.iloc[hi_pos]), float(low.iloc[lo_pos])
    if hi <= lo:
        return None
    up = hi_ts > lo_ts
    span = hi - lo
    levels = [(r, hi - span * r if up else lo + span * r) for r in FIB_RATIOS]
    return Fibonacci(
        high=hi,
        high_date=hi_ts.date(),
        low=lo,
        low_date=lo_ts.date(),
        trend="alcista" if up else "bajista",
        levels=levels,
    )
