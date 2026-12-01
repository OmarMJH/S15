"""Finnhub: perfil, pares, analistas, eventos, insiders y noticias (PLAN.md 3.6, Anexo A).

Plan gratuito: 60 peticiones/min; aquí ~48/min (PLAN.md 3.8). La key va en el parámetro
`token`, que nunca se guarda (ver `base.SECRET_PARAMS`). Un 401 es key inválida; un 403, un
endpoint que no entra en el plan (los de pago no se usan).

Finnhub responde 200 con `{}` o `[]` cuando no conoce el ticker o no tiene datos (ETFs,
emisores 20-F): eso es `EmptyData` en el perfil y una lista vacía en lo demás.
"""

from datetime import UTC, date, datetime
from typing import Any

from app.providers.base import (
    EmptyData,
    HttpProvider,
    InvalidResponse,
    NotConfigured,
    ProviderError,
    RateLimiter,
)
from app.providers.schemas import (
    EarningsEventIn,
    EarningsSurpriseIn,
    InsiderTransactionIn,
    NewsIn,
    ProfileIn,
    RecommendationIn,
)

BASE_URL = "https://finnhub.io/api/v1"


class NotInPlan(ProviderError):
    """El endpoint no entra en el plan contratado (403)."""


def _date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int | None:
    number = _float(value)
    return None if number is None else int(number)


class FinnhubProvider(HttpProvider):
    name = "finnhub"

    def __init__(self, *, api_key: str | None, limiter: RateLimiter | None = None, **kwargs: Any):
        super().__init__(limiter=limiter or RateLimiter(rate=0.8, burst=5), **kwargs)
        self.api_key = api_key

    def _get(
        self, endpoint: str, params: dict[str, Any], *, instrument_id: int | None = None
    ) -> Any:
        if not self.api_key:
            raise NotConfigured(self.name, "falta FINNHUB_API_KEY en .env")
        try:
            return self.get_json(
                endpoint,
                f"{BASE_URL}/{endpoint}",
                {**params, "token": self.api_key},
                instrument_id=instrument_id,
            )
        except ProviderError as exc:
            if exc.status == 401:
                raise NotConfigured(self.name, "FINNHUB_API_KEY inválida (401)") from exc
            if exc.status == 403:
                raise NotInPlan(
                    self.name, f"{endpoint} no entra en el plan de Finnhub", status=403
                ) from exc
            raise

    def _list(self, data: Any, endpoint: str, key: str | None = None) -> list[dict[str, Any]]:
        items = data.get(key) if key is not None and isinstance(data, dict) else data
        if items is None:
            return []
        if not isinstance(items, list):
            raise InvalidResponse(self.name, f"se esperaba una lista en {endpoint}")
        return [i for i in items if isinstance(i, dict)]

    # --- Perfil y pares (2.5) --------------------------------------------------------------

    def get_profile(self, symbol: str, *, instrument_id: int | None = None) -> ProfileIn:
        data = self._get("stock/profile2", {"symbol": symbol}, instrument_id=instrument_id)
        if not isinstance(data, dict) or not data:
            raise EmptyData(self.name, f"sin perfil para {symbol}")
        return ProfileIn(
            name=data.get("name") or None,
            industry=(data.get("finnhubIndustry") or "").strip() or None,
            country=data.get("country") or None,
            ipo=_date(data.get("ipo")),
            website=data.get("weburl") or None,
        )

    def get_peers(self, symbol: str, *, instrument_id: int | None = None) -> list[str]:
        """Pares de la misma industria según Finnhub, sin el propio ticker."""
        data = self._get("stock/peers", {"symbol": symbol}, instrument_id=instrument_id)
        if not isinstance(data, list):
            raise InvalidResponse(self.name, "se esperaba una lista en stock/peers")
        own = symbol.upper()
        peers: list[str] = []
        for raw in data:
            peer = str(raw).strip().upper().replace(".", "-")
            if peer and peer != own and peer not in peers:
                peers.append(peer)
        return peers

    # --- Analistas y eventos (2.6) ---------------------------------------------------------

    def get_recommendations(
        self, symbol: str, *, instrument_id: int | None = None
    ) -> list[RecommendationIn]:
        endpoint = "stock/recommendation"
        data = self._get(endpoint, {"symbol": symbol}, instrument_id=instrument_id)
        out = []
        for item in self._list(data, endpoint):
            period = _date(item.get("period"))
            if period is None:
                continue
            out.append(
                RecommendationIn(
                    period=period,
                    strong_buy=_int(item.get("strongBuy")) or 0,
                    buy=_int(item.get("buy")) or 0,
                    hold=_int(item.get("hold")) or 0,
                    sell=_int(item.get("sell")) or 0,
                    strong_sell=_int(item.get("strongSell")) or 0,
                )
            )
        return out

    def get_earnings_surprises(
        self, symbol: str, *, instrument_id: int | None = None
    ) -> list[EarningsSurpriseIn]:
        endpoint = "stock/earnings"
        data = self._get(endpoint, {"symbol": symbol}, instrument_id=instrument_id)
        out = []
        for item in self._list(data, endpoint):
            period = _date(item.get("period"))
            if period is None:
                continue
            out.append(
                EarningsSurpriseIn(
                    period_end=period,
                    fiscal_year=_int(item.get("year")),
                    fiscal_quarter=_int(item.get("quarter")),
                    eps_actual=_float(item.get("actual")),
                    eps_estimate=_float(item.get("estimate")),
                    surprise_pct=_float(item.get("surprisePercent")),
                )
            )
        return out

    def get_earnings_calendar(
        self, symbol: str, start: date, end: date, *, instrument_id: int | None = None
    ) -> list[EarningsEventIn]:
        endpoint = "calendar/earnings"
        params = {"symbol": symbol, "from": start.isoformat(), "to": end.isoformat()}
        data = self._get(endpoint, params, instrument_id=instrument_id)
        out = []
        for item in self._list(data, endpoint, "earningsCalendar"):
            day = _date(item.get("date"))
            if day is None or str(item.get("symbol", symbol)).upper() != symbol.upper():
                continue
            out.append(
                EarningsEventIn(
                    date=day,
                    hour=(item.get("hour") or None),
                    fiscal_year=_int(item.get("year")),
                    fiscal_quarter=_int(item.get("quarter")),
                    eps_estimate=_float(item.get("epsEstimate")),
                    eps_actual=_float(item.get("epsActual")),
                    revenue_estimate=_float(item.get("revenueEstimate")),
                    revenue_actual=_float(item.get("revenueActual")),
                )
            )
        return out

    def get_insider_transactions(
        self, symbol: str, since: date, *, instrument_id: int | None = None
    ) -> list[InsiderTransactionIn]:
        endpoint = "stock/insider-transactions"
        params = {"symbol": symbol, "from": since.isoformat()}
        data = self._get(endpoint, params, instrument_id=instrument_id)
        out = []
        for item in self._list(data, endpoint, "data"):
            filed = _date(item.get("filingDate"))
            change = _float(item.get("change"))
            ident = str(item.get("id") or "")
            if filed is None or change is None or not ident:
                continue
            price = _float(item.get("transactionPrice"))
            out.append(
                InsiderTransactionIn(
                    # Un Formulario 4 trae varias líneas con el mismo id.
                    id=f"{ident}:{item.get('name')}:{item.get('transactionDate')}:"
                    f"{item.get('transactionCode')}:{change}:{price}",
                    name=str(item.get("name") or "—"),
                    filing_date=filed,
                    transaction_date=_date(item.get("transactionDate")),
                    code=str(item.get("transactionCode") or "?"),
                    shares=change,
                    price=price if price else None,
                    shares_after=_float(item.get("share")),
                    derivative=bool(item.get("isDerivative")),
                )
            )
        return out

    def get_company_news(
        self, symbol: str, start: date, end: date, *, instrument_id: int | None = None
    ) -> list[NewsIn]:
        endpoint = "company-news"
        params = {"symbol": symbol, "from": start.isoformat(), "to": end.isoformat()}
        data = self._get(endpoint, params, instrument_id=instrument_id)
        out = []
        for item in self._list(data, endpoint):
            url, headline, ts = item.get("url"), item.get("headline"), _int(item.get("datetime"))
            if not url or not headline or not ts:
                continue
            out.append(
                NewsIn(
                    url=str(url),
                    published_at=datetime.fromtimestamp(ts, tz=UTC),
                    headline=str(headline).strip(),
                    summary=(str(item.get("summary") or "").strip() or None),
                    publisher=item.get("source") or None,
                )
            )
        return out
