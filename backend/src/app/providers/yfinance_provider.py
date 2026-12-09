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
import json
import logging
import math
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any, Literal, Protocol

import pandas as pd

from app.core.market_calendar import NEW_YORK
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
from app.providers.schemas import (
    CorporateActionIn,
    EstimateIn,
    HolderIn,
    IntradayBarIn,
    IntradayIn,
    OwnershipIn,
    PriceBar,
    PriceHistory,
    PriceTargetIn,
    QuoteIn,
    QuoteInfoIn,
    RosterIn,
    ShortInterestIn,
)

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


def _moment(value: Any) -> datetime | None:
    """Hora de Yahoo (segundos Unix o un Timestamp con zona, según la versión) → UTC."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, int | float):
            ts = pd.Timestamp(int(value), unit="s", tz="UTC")
        else:
            ts = pd.Timestamp(value)
            ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
        moment: datetime = ts.to_pydatetime().astimezone(UTC)
    except (TypeError, ValueError, OverflowError):  # incluye NaT
        return None
    return moment


INTRADAY_PERIOD = "5d"  # las últimas 5 sesiones (vista Semana)
INTRADAY_INTERVAL = "15m"
_QUOTE_META = (
    "regularMarketPrice",
    "regularMarketTime",
    "regularMarketDayHigh",
    "regularMarketDayLow",
    "regularMarketVolume",
)


def _bars(frame: pd.DataFrame) -> list[IntradayBarIn]:
    if frame.empty:
        return []
    index = pd.DatetimeIndex(frame.index)
    index = index.tz_localize(NEW_YORK) if index.tz is None else index
    data = frame.reindex(columns=["Open", "High", "Low", "Close", "Volume"])
    bars: list[IntradayBarIn] = []
    for ts, op, hi, lo, cl, vol in zip(index, *(data[c].to_numpy() for c in data), strict=True):
        close, volume = _num(cl), _num(vol)
        if close is None or close <= 0:
            continue
        bars.append(
            IntradayBarIn(
                ts=ts.to_pydatetime().astimezone(UTC),
                open=_num(op),
                high=_num(hi),
                low=_num(lo),
                close=close,
                volume=int(volume) if volume is not None else None,
            )
        )
    return bars


def parse_intraday(symbol: str, frame: pd.DataFrame, meta: dict[str, Any]) -> IntradayIn | None:
    """Barras de 15 minutos y cotización de `history(period="5d", interval="15m")`.

    El precio, la hora, el máximo, el mínimo y el volumen del día salen del metadato
    (`regularMarket*`); la apertura, de la primera barra de esa sesión. Si al metadato le falta
    el máximo o el mínimo, salen de las barras; el volumen no, porque el de las barras de 15 min
    no cuadra con el del día (llega a sumar casi el triple).
    """
    quote_at = _moment(meta.get("regularMarketTime"))
    if quote_at is None:
        return None
    try:
        bars = _bars(frame)
        day = quote_at.astimezone(NEW_YORK).date()
        today = [b for b in bars if b.ts.astimezone(NEW_YORK).date() == day]
        price = _num(meta.get("regularMarketPrice")) or (bars[-1].close if bars else None)
        high = _num(meta.get("regularMarketDayHigh"))
        low = _num(meta.get("regularMarketDayLow"))
        volume = _num(meta.get("regularMarketVolume"))
    except (TypeError, ValueError):
        return None
    if price is None or price <= 0:
        return None
    highs = [b.high for b in today if b.high is not None]
    lows = [b.low for b in today if b.low is not None]
    quote = QuoteIn(
        symbol=symbol,
        price=price,
        quote_at=quote_at,
        open=today[0].open if today else None,
        high=high or (max(highs) if highs else None),
        low=low or (min(lows) if lows else None),
        volume=int(volume) if volume is not None else None,
    )
    return IntradayIn(symbol=symbol, quote=quote, bars=bars)


# --- Analistas, propiedad y short interest (entregable 2.6) --------------------------------
# yfinance no tiene contrato: cada campo se lee con tolerancia y lo que falte queda en None.

ESTIMATE_PERIODS = ("0q", "+1q", "0y", "+1y")
TREND_COLUMNS = {
    "current": "current",
    "7daysAgo": "7d",
    "30daysAgo": "30d",
    "60daysAgo": "60d",
    "90daysAgo": "90d",
}
REVISION_COLUMNS = {
    "upLast7days": "up_7d",
    "upLast30days": "up_30d",
    "downLast7Days": "down_7d",
    "downLast7days": "down_7d",
    "downLast30days": "down_30d",
}


def _value(value: Any) -> float | None:
    try:
        return _num(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int | None:
    number = _value(value)
    return None if number is None else int(number)


def _epoch_date(value: Any) -> date | None:
    number = _value(value)
    if number is None or number <= 0:
        return None
    return pd.Timestamp(int(number), unit="s", tz="UTC").date()


def _ts_date(value: Any) -> date | None:
    if value is None:
        return None
    try:
        ts = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(ts) else ts.date()


def _frame(value: Any) -> pd.DataFrame:
    return value if isinstance(value, pd.DataFrame) else pd.DataFrame()


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """DataFrame → registros JSON (para `raw_responses`)."""
    if frame.empty:
        return []
    return [{str(k): v for k, v in row.items()} for row in frame.reset_index().to_dict("records")]


def parse_quote_info(info: dict[str, Any]) -> QuoteInfoIn:
    target = PriceTargetIn(
        low=_value(info.get("targetLowPrice")),
        mean=_value(info.get("targetMeanPrice")),
        median=_value(info.get("targetMedianPrice")),
        high=_value(info.get("targetHighPrice")),
        analysts=_int(info.get("numberOfAnalystOpinions")),
    )
    short: list[ShortInterestIn] = []
    current = _epoch_date(info.get("dateShortInterest"))
    shares = _value(info.get("sharesShort"))
    if current is not None and shares is not None:
        ratio = _value(info.get("shortRatio"))
        short.append(
            ShortInterestIn(
                settlement_date=current,
                short_shares=shares,
                pct_float=_value(info.get("shortPercentOfFloat")),
                days_to_cover=ratio,
            )
        )
        prior = _epoch_date(info.get("sharesShortPreviousMonthDate"))
        prior_shares = _value(info.get("sharesShortPriorMonth"))
        if prior is not None and prior_shares is not None and prior < current:
            short.append(
                ShortInterestIn(
                    settlement_date=prior,
                    short_shares=prior_shares,
                    pct_float=None,
                    days_to_cover=None,
                )
            )
    has_target = any(v is not None for v in (target.low, target.mean, target.high))
    return QuoteInfoIn(
        price_target=target if has_target else None,
        short_interest=short,
        ex_dividend=_epoch_date(info.get("exDividendDate")),
        dividend_payment=_epoch_date(info.get("dividendDate")),
        last_dividend=_value(info.get("lastDividendValue")),
    )


def parse_estimates(
    earnings: pd.DataFrame, revenue: pd.DataFrame, trend: pd.DataFrame, revisions: pd.DataFrame
) -> list[EstimateIn]:
    out = []
    for period in ESTIMATE_PERIODS:

        def get(frame: pd.DataFrame, column: str, period: str = period) -> Any:
            if period not in frame.index or column not in frame.columns:
                return None
            return frame.loc[period, column]

        estimate = EstimateIn(
            period=period,
            eps_avg=_value(get(earnings, "avg")),
            eps_low=_value(get(earnings, "low")),
            eps_high=_value(get(earnings, "high")),
            eps_year_ago=_value(get(earnings, "yearAgoEps")),
            eps_growth=_value(get(earnings, "growth")),
            eps_analysts=_int(get(earnings, "numberOfAnalysts")),
            revenue_avg=_value(get(revenue, "avg")),
            revenue_low=_value(get(revenue, "low")),
            revenue_high=_value(get(revenue, "high")),
            revenue_growth=_value(get(revenue, "growth")),
            revenue_analysts=_int(get(revenue, "numberOfAnalysts")),
            trend={key: _value(get(trend, col)) for col, key in TREND_COLUMNS.items()},
            revisions={
                key: _int(get(revisions, col))
                for col, key in REVISION_COLUMNS.items()
                if col in revisions.columns
            },
        )
        if estimate.eps_avg is not None or estimate.revenue_avg is not None:
            out.append(estimate)
    return out


def parse_ownership(
    major: pd.DataFrame, institutions: pd.DataFrame, roster: pd.DataFrame
) -> OwnershipIn:
    def breakdown(key: str) -> Any:
        if key not in major.index or "Value" not in major.columns:
            return None
        return major.loc[key, "Value"]

    holders = []
    for row in _records(institutions):
        when = _ts_date(row.get("Date Reported"))
        name = str(row.get("Holder") or "").strip()
        if when is None or not name:
            continue
        holders.append(
            HolderIn(
                holder=name,
                report_date=when,
                shares=_value(row.get("Shares")),
                value=_value(row.get("Value")),
                pct_held=_value(row.get("pctHeld")),
                pct_change=_value(row.get("pctChange")),
            )
        )
    people = [
        RosterIn(
            name=str(row["Name"]).strip(),
            position=(str(row.get("Position") or "").strip() or None),
            shares=_value(row.get("Shares Owned Directly")),
        )
        for row in _records(roster)
        if str(row.get("Name") or "").strip()
    ]
    return OwnershipIn(
        insiders_pct=_value(breakdown("insidersPercentHeld")),
        institutions_pct=_value(breakdown("institutionsPercentHeld")),
        institutions_float_pct=_value(breakdown("institutionsFloatPercentHeld")),
        institutions_count=_int(breakdown("institutionsCount")),
        holders=holders,
        roster=people,
    )


def _jsonable(data: Any) -> Any:
    if isinstance(data, pd.DataFrame):
        return _records(data)
    if isinstance(data, dict):
        return {k: _jsonable(v) for k, v in data.items()}
    return data


class _AnalysisMixin:
    """Métodos de 2.6 sobre `YFinanceProvider` (comparten limitador y bitácora)."""

    name: str
    limiter: RateLimiter
    recorder: Recorder
    ticker_factory: Callable[[str], Any]
    max_attempts: int
    backoff_base: float
    sleep: Callable[[float], None]

    def _fetch(
        self, endpoint: str, symbol: str, read: Callable[[Any], Any], instrument_id: int | None
    ) -> Any:
        def attempt() -> Any:
            self.limiter.acquire()
            started = time.perf_counter()
            try:
                data = read(self.ticker_factory(symbol))
            except Exception as exc:
                error: ProviderError = (
                    RateLimited(self.name, "límite de peticiones")
                    if _is_rate_limit(exc)
                    else ProviderUnavailable(self.name, f"{type(exc).__name__}: {exc}")
                )
                self._log_call(endpoint, started, None, str(error))
                raise error from exc
            self._log_call(endpoint, started, 200, None)
            return data

        retrying = make_retrying(
            max_attempts=self.max_attempts,
            backoff_base=self.backoff_base,
            max_wait=60.0,
            sleep=self.sleep,
        )
        data = retrying(attempt)
        self.recorder.raw_response(
            RawRecord(
                provider=self.name,
                endpoint=endpoint,
                params={"symbol": symbol},
                status=200,
                payload=gzip.compress(json.dumps(_jsonable(data), default=str).encode()),
                instrument_id=instrument_id,
            )
        )
        return data

    def _log_call(
        self, endpoint: str, started: float, status: int | None, error: str | None
    ) -> None:
        self.recorder.api_call(
            CallRecord(
                provider=self.name,
                endpoint=endpoint,
                status=status,
                latency_ms=round((time.perf_counter() - started) * 1000),
                error=error,
            )
        )

    def get_quote_info(self, symbol: str, *, instrument_id: int | None = None) -> QuoteInfoIn:
        """Precio objetivo, short interest y fechas de dividendo (una consulta de `info`)."""
        info = self._fetch("info", symbol, lambda t: dict(t.info or {}), instrument_id)
        if not info or info.get("quoteType") in (None, "NONE"):
            raise EmptyData(self.name, f"sin datos de {symbol}")
        return parse_quote_info(info)

    def get_estimates(self, symbol: str, *, instrument_id: int | None = None) -> list[EstimateIn]:
        """Estimados de EPS e ingresos y su tendencia (una consulta de `earningsTrend`)."""
        frames = self._fetch(
            "estimates",
            symbol,
            lambda t: {
                "earnings": _frame(t.earnings_estimate),
                "revenue": _frame(t.revenue_estimate),
                "trend": _frame(t.eps_trend),
                "revisions": _frame(t.eps_revisions),
            },
            instrument_id,
        )
        return parse_estimates(
            frames["earnings"], frames["revenue"], frames["trend"], frames["revisions"]
        )

    def get_ownership(self, symbol: str, *, instrument_id: int | None = None) -> OwnershipIn:
        """Institucionales, % en manos de insiders e instituciones y roster de insiders."""
        frames = self._fetch(
            "holders",
            symbol,
            lambda t: {
                "major": _frame(t.major_holders),
                "institutions": _frame(t.institutional_holders),
                "roster": _frame(t.insider_roster_holders),
            },
            instrument_id,
        )
        return parse_ownership(frames["major"], frames["institutions"], frames["roster"])


class YFinanceProvider(_AnalysisMixin):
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

    def get_intraday(self, symbol: str) -> IntradayIn:
        """Cotización y barras de 15 minutos de las últimas 5 sesiones, en una sola consulta.

        No se guarda la respuesta cruda: las barras quedan en `intraday_bars` y se reescriben
        en cada consulta; el cierre oficial llega con `get_history`.
        """
        retrying = make_retrying(
            max_attempts=self.max_attempts,
            backoff_base=self.backoff_base,
            max_wait=60.0,
            sleep=self.sleep,
        )
        return retrying(self._download_intraday, symbol)

    def _download_intraday(self, symbol: str) -> IntradayIn:
        self.limiter.acquire()
        started = time.perf_counter()
        try:
            ticker = self.ticker_factory(symbol)
            frame = ticker.history(
                period=INTRADAY_PERIOD,
                interval=INTRADAY_INTERVAL,
                auto_adjust=False,
                actions=False,
                prepost=False,
            )
            meta = getattr(ticker, "history_metadata", None)
            getter = getattr(meta, "get", None)
            info = {k: getter(k) for k in _QUOTE_META} if callable(getter) else {}
        except Exception as exc:
            error: ProviderError = (
                RateLimited(self.name, "límite de peticiones")
                if _is_rate_limit(exc)
                else ProviderUnavailable(self.name, f"{type(exc).__name__}: {exc}")
            )
            self._record(started, None, str(error), endpoint="intraday")
            raise error from exc
        data = parse_intraday(symbol, frame if frame is not None else pd.DataFrame(), info)
        if data is None:
            self._record(started, 200, "respuesta sin precio", endpoint="intraday")
            raise EmptyData(self.name, f"sin cotización para {symbol}")
        self._record(started, 200, None, endpoint="intraday")
        return data

    def _record(
        self, started: float, status: int | None, error: str | None, *, endpoint: str = "history"
    ) -> None:
        self.recorder.api_call(
            CallRecord(
                provider=self.name,
                endpoint=endpoint,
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
