from datetime import UTC, date, datetime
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


def test_info_precio_objetivo_short_y_dividendo() -> None:
    from app.providers.yfinance_provider import parse_quote_info

    info = {
        "targetLowPrice": 250.0,
        "targetMeanPrice": 347.36,
        "targetMedianPrice": 356.5,
        "targetHighPrice": 425.0,
        "numberOfAnalystOpinions": 38,
        "sharesShort": 143471087,
        "shortPercentOfFloat": 0.0099,
        "shortRatio": 3.04,
        "dateShortInterest": 1794528000,  # 2026-11-13
        "sharesShortPriorMonth": 131591865,
        "sharesShortPreviousMonthDate": 1792022400,  # 2026-10-15
        "exDividendDate": 1794441600,  # 2026-11-12
        "lastDividendValue": 0.27,
    }

    parsed = parse_quote_info(info)

    assert parsed.price_target is not None
    assert (parsed.price_target.mean, parsed.price_target.analysts) == (347.36, 38)
    current, prior = parsed.short_interest
    assert (current.settlement_date, current.pct_float) == (date(2026, 11, 13), 0.0099)
    assert (prior.settlement_date, prior.short_shares) == (date(2026, 10, 15), 131591865)
    assert (parsed.ex_dividend, parsed.dividend_payment) == (date(2026, 11, 12), None)
    assert parse_quote_info({}).price_target is None


def test_estimados_y_propiedad() -> None:
    from app.providers.yfinance_provider import parse_estimates, parse_ownership

    idx = pd.Index(["0q", "+1q", "0y", "+1y"], name="period")
    earnings = pd.DataFrame(
        {"avg": [2.9, 2.1, 9.4, None], "low": [2.8, 1.8, 8.2, None],
         "numberOfAnalysts": [25, 23, 40, None], "growth": [0.03, 0.07, 0.05, None]},
        index=idx,
    )  # fmt: skip
    trend = pd.DataFrame({"current": [2.9], "90daysAgo": [2.8]}, index=pd.Index(["0q"]))
    revisions = pd.DataFrame({"upLast7days": [10], "downLast7Days": [4]}, index=pd.Index(["0q"]))

    estimates = parse_estimates(earnings, pd.DataFrame(), trend, revisions)

    assert [e.period for e in estimates] == ["0q", "+1q", "0y"]  # +1y sin datos
    assert (estimates[0].eps_avg, estimates[0].eps_analysts) == (2.9, 25)
    assert estimates[0].trend["90d"] == 2.8
    assert estimates[0].revisions == {"up_7d": 10, "down_7d": 4}

    major = pd.DataFrame(
        {"Value": [0.017, 0.665, 0.676, 7794.0]},
        index=pd.Index(["insidersPercentHeld", "institutionsPercentHeld",
                        "institutionsFloatPercentHeld", "institutionsCount"]),
    )  # fmt: skip
    institutions = pd.DataFrame(
        [{"Date Reported": pd.Timestamp("2026-09-30"), "Holder": "Blackrock Inc.",
          "pctHeld": 0.0796, "Shares": 1.157e9, "Value": 4.096e11, "pctChange": -0.0051}]
    )  # fmt: skip
    roster = pd.DataFrame([{"Name": "COOK TIMOTHY D", "Position": "Officer and Director"}])

    own = parse_ownership(major, institutions, roster)

    assert (own.institutions_pct, own.institutions_count) == (0.665, 7794)
    assert own.holders[0].report_date == date(2026, 9, 30)
    assert own.roster[0].position == "Officer and Director"
    assert parse_ownership(pd.DataFrame(), pd.DataFrame(), pd.DataFrame()).holders == []


# --- Cotización y barras de 15 minutos ------------------------------------------------------


def intraday_frame(rows: list[tuple[str, dict[str, float]]]) -> pd.DataFrame:
    """Forma de `history(interval="15m")`: índice con la hora de inicio de cada barra en NY."""
    index = pd.DatetimeIndex([pd.Timestamp(ts, tz="America/New_York") for ts, _ in rows])
    return pd.DataFrame([r for _, r in rows], index=index.rename("Datetime"))


FIFTEEN = intraday_frame(
    [
        ("2026-12-04 15:45", bar(350.0)),  # viernes
        ("2026-12-07 09:30", {**bar(348.0), "Open": 347.5, "High": 349.0, "Low": 347.0}),
        ("2026-12-07 09:45", {**bar(349.0), "High": 352.0, "Low": 348.0, "Volume": 500_000}),
        ("2026-12-07 10:00", {**bar(float("nan")), "Volume": float("nan")}),  # fila vacía
        ("2026-12-07 10:45", {**bar(349.4), "High": 350.0, "Low": 345.0, "Volume": 70_000}),
    ]
)


def test_intradia_con_la_cotizacion_del_metadato() -> None:
    meta = {
        "regularMarketPrice": 349.46,
        "regularMarketTime": pd.Timestamp("2026-12-07 11:00:01-05:00"),
        "regularMarketDayHigh": 352.5,
        "regularMarketDayLow": 344.9,
        "regularMarketVolume": 1_600_000,
    }
    recorder = MemoryRecorder()
    ticker = FakeTicker(FIFTEEN, meta)

    data = provider(ticker, recorder).get_intraday("AAPL")

    assert [b.ts for b in data.bars] == [
        datetime(2026, 12, 4, 20, 45, tzinfo=UTC),
        datetime(2026, 12, 7, 14, 30, tzinfo=UTC),
        datetime(2026, 12, 7, 14, 45, tzinfo=UTC),
        datetime(2026, 12, 7, 15, 45, tzinfo=UTC),
    ]
    assert data.bars[-1].close == 349.4
    quote = data.quote
    assert quote.price == 349.46  # el del metadato, no el cierre de la barra
    assert quote.quote_at == datetime(2026, 12, 7, 16, 0, 1, tzinfo=UTC)
    assert quote.open == 347.5  # la primera barra de la sesión
    assert (quote.high, quote.low, quote.volume) == (352.5, 344.9, 1_600_000)
    assert ticker.calls == [
        {
            "period": "5d",
            "interval": "15m",
            "auto_adjust": False,
            "actions": False,
            "prepost": False,
        }
    ]
    assert recorder.calls[0].endpoint == "intraday"
    assert recorder.raws == []  # no guarda respuesta cruda


def test_sin_datos_del_dia_en_el_metadato_usa_las_barras_menos_el_volumen() -> None:
    # Hora en segundos Unix (otra versión de yfinance) y sin máximo, mínimo ni volumen.
    at = int(pd.Timestamp("2026-12-07 11:00:01-05:00").timestamp())
    quote = provider(FakeTicker(FIFTEEN, {"regularMarketPrice": 349.46, "regularMarketTime": at}))
    data = quote.get_intraday("X").quote
    assert data.quote_at == datetime(2026, 12, 7, 16, 0, 1, tzinfo=UTC)
    # El volumen de las barras no se suma: no cuadra con el del día.
    assert (data.high, data.low, data.volume) == (352.0, 345.0, None)


def test_antes_de_abrir_el_dia_es_el_de_la_cotizacion() -> None:
    friday_close = int(pd.Timestamp("2026-12-04 16:00:00-05:00").timestamp())
    friday = FIFTEEN.iloc[:1]
    data = provider(
        FakeTicker(friday, {"regularMarketPrice": 350.1, "regularMarketTime": friday_close})
    ).get_intraday("X")
    assert data.quote.quote_at == datetime(2026, 12, 4, 21, 0, tzinfo=UTC)
    assert data.quote.open == pytest.approx(350.0 * 0.99)


def test_sin_precio_es_empty_data() -> None:
    recorder = MemoryRecorder()
    meta = {"regularMarketTime": pd.Timestamp("2026-12-07 11:00:01-05:00")}
    with pytest.raises(EmptyData):
        provider(FakeTicker(pd.DataFrame(), meta), recorder).get_intraday("X")
    assert recorder.calls[0].error == "respuesta sin precio"
    with pytest.raises(EmptyData):  # sin hora tampoco sirve
        provider(FakeTicker(FIFTEEN, {"regularMarketPrice": 10.0})).get_intraday("X")
