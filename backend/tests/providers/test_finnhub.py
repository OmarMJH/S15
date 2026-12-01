"""Adaptador de Finnhub con respuestas grabadas del spike 0.5 (recortadas)."""

from datetime import UTC, date, datetime
from typing import Any

import httpx2
import pytest

from app.providers.base import EmptyData, MemoryRecorder, NotConfigured, RateLimiter
from app.providers.finnhub import FinnhubProvider, NotInPlan

PROFILE = {
    "ticker": "AAPL",
    "name": "Apple Inc.",
    "country": "US",
    "ipo": "1980-12-12",
    "marketCapitalization": 5144392.4,
    "finnhubIndustry": "Technology",
    "weburl": "https://www.apple.com/",
}
INSIDERS = {
    "data": [
        {
            "name": "Newstead Jennifer",
            "share": 25200,
            "change": -2398,
            "filingDate": "2026-11-19",
            "transactionDate": "2026-11-17",
            "transactionCode": "S",
            "transactionPrice": 352.77,
            "id": "0001140361-26-044952",
            "isDerivative": False,
        },
        {  # regalo: precio 0 → sin precio
            "name": "LEVINSON ARTHUR D",
            "share": 3559576,
            "change": -50000,
            "filingDate": "2026-11-18",
            "transactionDate": "2026-11-16",
            "transactionCode": "G",
            "transactionPrice": 0,
            "id": "0001140361-26-044773",
            "isDerivative": False,
        },
        {"name": "Sin fecha", "change": 1, "id": "x"},  # se descarta
    ],
    "symbol": "AAPL",
}


def provider(
    routes: dict[str, Any], seen: list[httpx2.Request], key: str | None = "clave-secreta"
) -> tuple[FinnhubProvider, MemoryRecorder]:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        for suffix, body in routes.items():
            if request.url.path.endswith(suffix):
                if isinstance(body, httpx2.Response):
                    return body
                return httpx2.Response(200, json=body)
        return httpx2.Response(404)

    recorder = MemoryRecorder()
    return (
        FinnhubProvider(
            api_key=key,
            limiter=RateLimiter(rate=1000, burst=1000),
            recorder=recorder,
            client=httpx2.Client(transport=httpx2.MockTransport(handler)),
            sleep=lambda s: None,
        ),
        recorder,
    )


def test_perfil_y_la_key_no_se_guarda() -> None:
    seen: list[httpx2.Request] = []
    p, recorder = provider({"/stock/profile2": PROFILE}, seen)

    profile = p.get_profile("AAPL")

    assert (profile.name, profile.industry, profile.country) == ("Apple Inc.", "Technology", "US")
    assert profile.ipo == date(1980, 12, 12)
    assert seen[0].url.params["token"] == "clave-secreta"
    assert recorder.raws[0].params == {"symbol": "AAPL", "token": "***"}


def test_perfil_vacio_de_un_etf() -> None:
    p, _ = provider({"/stock/profile2": {}}, [])
    with pytest.raises(EmptyData):
        p.get_profile("IAU")


def test_pares_sin_el_propio_ticker_ni_repetidos() -> None:
    p, _ = provider({"/stock/peers": ["AAPL", "DELL", "wdc", "BRK.B", "DELL"]}, [])
    assert p.get_peers("AAPL") == ["DELL", "WDC", "BRK-B"]


def test_sin_key_no_hace_peticiones() -> None:
    seen: list[httpx2.Request] = []
    p, _ = provider({}, seen, key=None)
    with pytest.raises(NotConfigured, match="FINNHUB_API_KEY"):
        p.get_peers("AAPL")
    assert seen == []


@pytest.mark.parametrize(
    ("status", "error", "match"),
    [(401, NotConfigured, "inválida"), (403, NotInPlan, "no entra en el plan")],
)
def test_key_invalida_y_endpoint_de_pago(status: int, error: type, match: str) -> None:
    p, _ = provider({"/stock/peers": httpx2.Response(status, json={"error": "x"})}, [])
    with pytest.raises(error, match=match):
        p.get_peers("AAPL")


def test_recomendaciones_y_sorpresas() -> None:
    routes = {
        "/stock/recommendation": [
            {"period": "2026-11-01", "strongBuy": 11, "buy": 19, "hold": 15, "sell": 3,
             "strongSell": 1},
            {"period": None, "buy": 1},
        ],
        "/stock/earnings": [
            {"estimate": 2.0263, "actual": 2.1, "period": "2026-09-30", "surprisePercent": 3.6372,
             "year": 2026, "quarter": 4},
        ],
    }  # fmt: skip
    p, _ = provider(routes, [])

    (rec,) = p.get_recommendations("AAPL")
    (surprise,) = p.get_earnings_surprises("AAPL")

    assert (rec.period, rec.strong_buy, rec.strong_sell) == (date(2026, 11, 1), 11, 1)
    assert (surprise.period_end, surprise.fiscal_quarter) == (date(2026, 9, 30), 4)
    assert surprise.surprise_pct == pytest.approx(3.6372)


def test_calendario_solo_del_ticker() -> None:
    body = {
        "earningsCalendar": [
            {"symbol": "AAPL", "date": "2027-01-28", "hour": "amc", "quarter": 1, "year": 2027,
             "epsEstimate": 2.91, "revenueEstimate": 156429989490},
            {"symbol": "AAON", "date": "2027-03-01", "hour": ""},
        ]
    }  # fmt: skip
    seen: list[httpx2.Request] = []
    p, _ = provider({"/calendar/earnings": body}, seen)

    (event,) = p.get_earnings_calendar("AAPL", date(2026, 12, 1), date(2027, 3, 1))

    assert (event.date, event.hour, event.eps_estimate) == (date(2027, 1, 28), "amc", 2.91)
    assert seen[0].url.params["symbol"] == "AAPL"


def test_insiders() -> None:
    p, _ = provider({"/stock/insider-transactions": INSIDERS}, [])

    sale, gift = p.get_insider_transactions("AAPL", date(2025, 1, 1))

    assert (sale.name, sale.code, sale.shares, sale.price) == (
        "Newstead Jennifer",
        "S",
        -2398,
        352.77,
    )
    assert sale.shares_after == 25200
    assert gift.price is None
    assert sale.id != gift.id


def test_noticias() -> None:
    news = [
        {"datetime": 1796124541, "headline": " Titular ", "url": "https://x/1", "source": "Yahoo",
         "summary": ""},
        {"datetime": 0, "headline": "sin fecha", "url": "https://x/2"},
    ]  # fmt: skip
    p, _ = provider({"/company-news": news}, [])

    (item,) = p.get_company_news("AAPL", date(2026, 11, 1), date(2026, 12, 1))

    assert item.headline == "Titular"
    assert item.summary is None
    assert item.published_at == datetime.fromtimestamp(1796124541, tz=UTC)
