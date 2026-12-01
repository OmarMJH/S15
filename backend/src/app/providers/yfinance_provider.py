"""Precios y acciones corporativas desde yfinance (PLAN.md 1.16, D1/D2).

yfinance no es una API oficial: puede responder vacío o con 429 sin aviso. Por eso va detrás
del limitador (1 petición cada ~1.5 s) y con reintentos, y la cadena de precios puede caer a
un respaldo (Alpaca/Tiingo, cuando se implementen).

Con `auto_adjust=False`, `Close` viene ajustado solo por splits y `Adj Close` por splits y
dividendos, que es justo lo que guarda `prices_daily`.

La misma respuesta trae `instrumentType` (EQUITY, ETF, MUTUALFUND…): con eso se corrige el
tipo del instrumento sin otra llamada. Así VOO o un fideicomiso de oro como IAU (que sí
presenta 10-K) se tratan como ETF.
"""

import gzip
import logging
import math
import time
from collections.abc import Callable
from datetime import date
from typing import Any, Literal, Protocol

import pandas as pd

from app.providers.base import (
    CallRecord,
    EmptyData,
    InvalidResponse,
    NullRecorder,
    ProviderError,
    ProviderUnavailable,
    RateLimited,
    RateLimiter,
    RawRecord,
    Recorder,
    make_retrying,
)
from app.providers.schemas import CorporateActionIn, PriceBar, PriceHistory

log = logging.getLogger(__name__)

REQUIRED_COLUMNS = ("Open", "High", "Low", "Close", "Adj Close", "Volume")
# `instrumentType` de Yahoo → tipo interno. Los fondos mutuos tampoco tienen estados financieros.
INSTRUMENT_TYPES: dict[str, Literal["stock", "etf"]] = {
    "EQUITY": "stock",
    "ETF": "etf",
    "MUTUALFUND": "etf",
}


class _Ticker(Protocol):
    def history(self, **kwargs: Any) -> pd.DataFrame: ...


def _default_ticker_factory(symbol: str) -> _Ticker:
    import yfinance as yf  # importación diferida: carga pesada y solo se usa en producción

    ticker: _Ticker = yf.Ticker(symbol)
    return ticker


def _is_rate_limit(exc: Exception) -> bool:
    return type(exc).__name__ == "YFRateLimitError" or "Too Many Requests" in str(exc)


def _metadata(ticker: Any) -> dict[str, Any]:
    """Tipo y nombre del metadato de `history()` (ya está en memoria: no hace otra petición).

    yfinance lo entrega como un objeto tipo diccionario con claves de carga diferida
    (`tradingPeriods` haría otra llamada), así que solo se leen las claves necesarias.
    """
    try:
        meta = getattr(ticker, "history_metadata", None)
        getter = getattr(meta, "get", None)
        if not callable(getter):
            return {}
        return {key: getter(key) for key in ("instrumentType", "longName", "shortName")}
    except Exception:  # el tipo es opcional: nunca tumba la descarga
        return {}


def _num(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return None if math.isnan(number) else number


class YFinanceProvider:
    name = "yfinance"

    def __init__(
        self,
        *,
        limiter: RateLimiter | None = None,
        recorder: Recorder | None = None,
        ticker_factory: Callable[[str], _Ticker] = _default_ticker_factory,
        max_attempts: int = 3,
        backoff_base: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.limiter = limiter or RateLimiter(rate=1 / 1.5)
        self.recorder: Recorder = recorder or NullRecorder()
        self.ticker_factory = ticker_factory
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base
        self.sleep = sleep

    def get_history(
        self, symbol: str, start: date | None = None, *, instrument_id: int | None = None
    ) -> PriceHistory:
        """Historial diario completo (sin `start`) o desde `start`."""
        retrying = make_retrying(
            max_attempts=self.max_attempts,
            backoff_base=self.backoff_base,
            max_wait=60.0,
            sleep=self.sleep,
        )
        frame, meta = retrying(self._download, symbol, start)
        self.recorder.raw_response(
            RawRecord(
                provider=self.name,
                endpoint="history",
                params={"symbol": symbol, "start": start.isoformat() if start else None},
                status=200,
                payload=gzip.compress(
                    frame.reset_index().to_json(orient="records", date_format="iso").encode()
                ),
                instrument_id=instrument_id,
            )
        )
        history = self._parse(symbol, frame)
        kind = INSTRUMENT_TYPES.get(str(meta.get("instrumentType") or "").upper())
        name = meta.get("longName") or meta.get("shortName")
        return history.model_copy(
            update={"instrument_type": kind, "name": str(name) if name else None}
        )

    def _download(self, symbol: str, start: date | None) -> tuple[pd.DataFrame, dict[str, Any]]:
        self.limiter.acquire()
        kwargs: dict[str, Any] = {"interval": "1d", "auto_adjust": False, "actions": True}
        if start is None:
            kwargs["period"] = "max"
        else:
            kwargs["start"] = start.isoformat()
        started = time.perf_counter()
        try:
            ticker = self.ticker_factory(symbol)
            frame = ticker.history(**kwargs)
        except Exception as exc:
            error: ProviderError = (
                RateLimited(self.name, "límite de peticiones")
                if _is_rate_limit(exc)
                else ProviderUnavailable(self.name, f"{type(exc).__name__}: {exc}")
            )
            self._record(started, None, str(error))
            raise error from exc
        if frame is None or frame.empty:
            self._record(started, 200, "respuesta vacía")
            raise EmptyData(self.name, f"sin precios para {symbol}")
        missing = [c for c in REQUIRED_COLUMNS if c not in frame.columns]
        if missing:
            self._record(started, 200, f"faltan columnas {missing}")
            raise InvalidResponse(self.name, f"faltan columnas {missing} para {symbol}")
        self._record(started, 200, None)
        return frame, _metadata(ticker)

    def _record(self, started: float, status: int | None, error: str | None) -> None:
        self.recorder.api_call(
            CallRecord(
                provider=self.name,
                endpoint="history",
                status=status,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error=error,
            )
        )

    def _parse(self, symbol: str, frame: pd.DataFrame) -> PriceHistory:
        index = pd.DatetimeIndex(frame.index)
        if index.tz is not None:
            index = index.tz_localize(None)
        data = frame.reindex(columns=[*REQUIRED_COLUMNS, "Dividends", "Stock Splits"])
        columns = (data[c].to_numpy() for c in data.columns)
        bars: list[PriceBar] = []
        actions: list[CorporateActionIn] = []
        for ts, op, hi, lo, cl, adj, vol, div, split in zip(index, *columns, strict=True):
            day = ts.date()
            close, adj_close, volume = _num(cl), _num(adj), _num(vol)
            if close is None or adj_close is None or close <= 0 or adj_close <= 0:
                continue  # yfinance a veces devuelve filas vacías en días sin operación
            bars.append(
                PriceBar(
                    date=day,
                    open=_num(op),
                    high=_num(hi),
                    low=_num(lo),
                    close=close,
                    adj_close=adj_close,
                    volume=int(volume) if volume is not None else None,
                )
            )
            if dividend := _num(div):
                actions.append(CorporateActionIn(date=day, type="dividend", value=dividend))
            if factor := _num(split):
                actions.append(CorporateActionIn(date=day, type="split", value=factor))
        if not bars:
            raise EmptyData(self.name, f"sin precios válidos para {symbol}")
        return PriceHistory(symbol=symbol, bars=bars, actions=actions)
