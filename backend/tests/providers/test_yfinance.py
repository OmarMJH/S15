from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pytest

from app.providers.base import EmptyData, InvalidResponse, MemoryRecorder, RateLimited, RateLimiter
from app.providers.yfinance_provider import YFinanceProvider


def yf_frame(rows: list[dict[str, float]], start: str = "2024-06-06") -> pd.DataFrame:
    """DataFrame con la forma de `Ticker.history(auto_adjust=False, actions=True)`."""
    index = pd.date_range(start, periods=len(rows), freq="B", tz="America/New_York", name="Date")
    base = {"Dividends": 0.0, "Stock Splits": 0.0}
    return pd.DataFrame([{**base, **r} for r in rows], index=index)


def bar(close: float, adj: float | None = None, volume: float = 1_000) -> dict[str, float]:
    return {
        "Open": close * 0.99,
        "High": close * 1.01,
        "Low": close * 0.98,
        "Close": close,
        "Adj Close": adj if adj is not None else close,
        "Volume": volume,
    }


class FakeTicker:
    def __init__(
        self, result: pd.DataFrame | Exception, metadata: dict[str, Any] | None = None
    ) -> None:
        self.result = result
        self.calls: list[dict[str, Any]] = []
        self.history_metadata = metadata or {}

    def history(self, **kwargs: Any) -> pd.DataFrame:
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def provider(ticker: FakeTicker, recorder: MemoryRecorder | None = None) -> YFinanceProvider:
    return YFinanceProvider(
        limiter=RateLimiter(rate=1000, burst=1000),
        recorder=recorder or MemoryRecorder(),
        ticker_factory=lambda symbol: ticker,
        sleep=lambda s: None,
    )


def test_convierte_barras_y_acciones_corporativas() -> None:
    frame = yf_frame(
        [
            bar(1200.0, 1198.0),
            {**bar(120.0, 119.8), "Stock Splits": 10.0},
            {**bar(121.0, 120.9), "Dividends": 0.01},
        ]
    )
    recorder = MemoryRecorder()
    ticker = FakeTicker(frame)

    history = provider(ticker, recorder).get_history("NVDA")

    assert [b.date for b in history.bars] == [date(2024, 6, 6), date(2024, 6, 7), date(2024, 6, 10)]
    assert history.bars[1].close == 120.0
    assert history.bars[1].adj_close == 119.8
    assert history.bars[0].volume == 1000
    assert [(a.date, a.type, a.value) for a in history.actions] == [
        (date(2024, 6, 7), "split", 10.0),
        (date(2024, 6, 10), "dividend", 0.01),
    ]
    assert ticker.calls == [
        {"interval": "1d", "auto_adjust": False, "actions": True, "period": "max"}
    ]
    assert recorder.raws[0].params == {"symbol": "NVDA", "start": None}
    assert recorder.calls[0].status == 200


def test_desde_fecha_pide_solo_el_tramo() -> None:
    ticker = FakeTicker(yf_frame([bar(10.0)]))
    provider(ticker).get_history("AAPL", date(2024, 6, 1))
    assert ticker.calls[0]["start"] == "2024-06-01"
    assert "period" not in ticker.calls[0]


def test_descarta_filas_sin_precio() -> None:
    frame = yf_frame([bar(10.0), {**bar(11.0), "Close": np.nan, "Adj Close": np.nan}, bar(12.0)])
    history = provider(FakeTicker(frame)).get_history("X")
    assert [b.close for b in history.bars] == [10.0, 12.0]


def test_respuesta_vacia_es_empty_data() -> None:
    recorder = MemoryRecorder()
    with pytest.raises(EmptyData):
        provider(FakeTicker(pd.DataFrame()), recorder).get_history("NOEXISTE")
    assert recorder.calls[0].error == "respuesta vacía"


def test_faltan_columnas_es_respuesta_invalida() -> None:
    frame = yf_frame([bar(10.0)]).drop(columns=["Adj Close"])
    with pytest.raises(InvalidResponse):
        provider(FakeTicker(frame)).get_history("X")


def test_limite_de_peticiones_se_reintenta_y_luego_falla() -> None:
    class YFRateLimitError(Exception):
        pass

    ticker = FakeTicker(YFRateLimitError("Too Many Requests. Rate limited."))
    with pytest.raises(RateLimited):
        provider(ticker).get_history("X")
    assert len(ticker.calls) == 3  # max_attempts


@pytest.mark.parametrize(
    ("instrument_type", "expected"),
    [("ETF", "etf"), ("MUTUALFUND", "etf"), ("EQUITY", "stock"), ("INDEX", None), (None, None)],
)
def test_tipo_de_instrumento_del_metadato(
    instrument_type: str | None, expected: str | None
) -> None:
    meta = {"instrumentType": instrument_type, "longName": "iShares Gold Trust"}
    ticker = FakeTicker(yf_frame([bar(50.0)]), meta)

    history = provider(ticker).get_history("IAU")

    assert history.instrument_type == expected
    assert history.name == "iShares Gold Trust"


def test_metadato_como_objeto_de_yfinance() -> None:
    # yfinance 1.8 entrega `HistoryMetadata`: tipo diccionario, no `dict`, con claves diferidas.
    class HistoryMetadata:
        def __init__(self, data: dict[str, Any]) -> None:
            self.data = data
            self.read: list[str] = []

        def get(self, key: str, default: Any = None) -> Any:
            self.read.append(key)
            return self.data.get(key, default)

    meta = HistoryMetadata({"instrumentType": "ETF", "shortName": "Vanguard S&P 500 ETF"})
    ticker = FakeTicker(yf_frame([bar(600.0)]))
    ticker.history_metadata = meta  # type: ignore[assignment]

    history = provider(ticker).get_history("VOO")

    assert (history.instrument_type, history.name) == ("etf", "Vanguard S&P 500 ETF")
    assert "tradingPeriods" not in meta.read


def test_sin_metadato_el_tipo_queda_sin_definir() -> None:
    class Broken(FakeTicker):
        @property
        def history_metadata(self) -> dict[str, Any]:  # type: ignore[override]
            raise RuntimeError("yfinance cambió")

        @history_metadata.setter
        def history_metadata(self, value: dict[str, Any]) -> None:
            pass

    history = provider(Broken(yf_frame([bar(50.0)]))).get_history("IAU")

    assert (history.instrument_type, history.name) == (None, None)
