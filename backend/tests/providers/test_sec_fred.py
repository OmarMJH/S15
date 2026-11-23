from datetime import date
from typing import Any

import httpx2
import pytest

from app.providers.base import EmptyData, MemoryRecorder, NotConfigured, ProviderError, RateLimiter
from app.providers.fred import FredProvider
from app.providers.sec_edgar import SecEdgarProvider, parse_company_facts

UA = "Prueba prueba@example.com"

TICKERS = {
    "fields": ["cik", "name", "ticker", "exchange"],
    "data": [[320193, "Apple Inc.", "AAPL", "Nasdaq"], [1045810, "NVIDIA CORP", "nvda", None]],
}
SUBMISSIONS = {
    "cik": "0000320193",
    "name": "Apple Inc.",
    "tickers": ["AAPL"],
    "exchanges": ["Nasdaq"],
    "sic": "3571",
    "sicDescription": "Electronic Computers",
    "fiscalYearEnd": "0928",
    "website": "",
    "filings": {
        "recent": {
            "accessionNumber": [
                "0000320193-24-000123",
                "0000320193-24-000081",
                "0000320193-24-000100",
            ],
            "form": ["10-K", "10-Q", "8-K"],
            "filingDate": ["2024-11-01", "2024-08-02", "2024-10-31"],
            "reportDate": ["2024-09-28", "2024-06-29", ""],
        }
    },
}
FACTS = {
    "cik": 320193,
    "entityName": "Apple Inc.",
    "facts": {
        "us-gaap": {
            "Assets": {
                "label": "Assets",
                "units": {
                    "USD": [
                        {
                            "end": "2024-09-28",
                            "val": 364980000000,
                            "accn": "0000320193-24-000123",
                            "fy": 2024,
                            "fp": "FY",
                            "form": "10-K",
                            "filed": "2024-11-01",
                            "frame": "CY2024Q3I",
                        }
                    ]
                },
            }
        }
    },
}


def mock_client(routes: dict[str, Any], seen: list[httpx2.Request]) -> httpx2.Client:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        for suffix, body in routes.items():
            if request.url.path.endswith(suffix):
                if isinstance(body, httpx2.Response):
                    return body
                return httpx2.Response(200, json=body)
        return httpx2.Response(404)

    return httpx2.Client(transport=httpx2.MockTransport(handler))


def sec(
    routes: dict[str, Any], seen: list[httpx2.Request], ua: str | None = UA
) -> SecEdgarProvider:
    return SecEdgarProvider(
        user_agent=ua,
        limiter=RateLimiter(rate=1000, burst=1000),
        recorder=MemoryRecorder(),
        client=mock_client(routes, seen),
        sleep=lambda s: None,
    )


def test_sec_sin_user_agent_no_hace_peticiones() -> None:
    seen: list[httpx2.Request] = []
    with pytest.raises(NotConfigured, match="SEC_USER_AGENT"):
        sec({}, seen, ua=None).get_submissions(320193)
    assert seen == []


def test_sec_envia_user_agent_y_lee_catalogo() -> None:
    seen: list[httpx2.Request] = []
    entries = sec({"company_tickers_exchange.json": TICKERS}, seen).get_ticker_catalog()

    assert seen[0].headers["User-Agent"] == UA
    assert [(e.ticker, e.cik, e.exchange) for e in entries] == [
        ("AAPL", 320193, "Nasdaq"),
        ("NVDA", 1045810, None),
    ]


def test_sec_submissions() -> None:
    seen: list[httpx2.Request] = []
    subs = sec({"CIK0000320193.json": SUBMISSIONS}, seen).get_submissions(320193)

    assert seen[0].url.path == "/submissions/CIK0000320193.json"
    assert subs.fiscal_year_end == "0928"
    assert subs.website is None
    assert subs.filer_type == "10-K"
    latest = subs.latest_periodic_filing()
    assert latest is not None
    assert (latest.form, latest.report_date) == ("10-K", date(2024, 9, 28))
    assert subs.filings[2].report_date is None


def test_sec_companyfacts() -> None:
    seen: list[httpx2.Request] = []
    facts = sec({"CIK0000320193.json": FACTS}, seen).get_company_facts(320193)

    assert seen[0].url.path == "/api/xbrl/companyfacts/CIK0000320193.json"
    fact = facts.facts["us-gaap"]["Assets"]["USD"][0]
    assert fact.start is None  # saldo de balance
    assert fact.val == 364_980_000_000
    assert fact.filed == date(2024, 11, 1)


def test_sec_403_apunta_al_user_agent() -> None:
    seen: list[httpx2.Request] = []
    provider = sec({"CIK0000320193.json": httpx2.Response(403)}, seen)
    with pytest.raises(ProviderError, match="SEC_USER_AGENT"):
        provider.get_submissions(320193)


def test_companyfacts_invalido() -> None:
    with pytest.raises(ProviderError, match="companyfacts inesperado"):
        parse_company_facts({"facts": {}})  # falta cik


def test_filer_type_de_emisor_extranjero() -> None:
    seen: list[httpx2.Request] = []
    foreign = {
        **SUBMISSIONS,
        "filings": {
            "recent": {
                "accessionNumber": ["1"],
                "form": ["20-F"],
                "filingDate": ["2024-04-01"],
                "reportDate": ["2023-12-31"],
            }
        },
    }
    subs = sec({"CIK0001046179.json": foreign}, seen).get_submissions(1046179)
    assert subs.filer_type == "20-F"
    assert subs.latest_periodic_filing() is None


# --- FRED --------------------------------------------------------------------------------

SERIES = {
    "seriess": [
        {"id": "DTB3", "title": "3-Month Treasury Bill", "units": "Percent", "frequency_short": "D"}
    ]
}
OBSERVATIONS = {
    "observations": [
        {"date": "2024-01-02", "value": "5.25"},
        {"date": "2024-01-03", "value": "."},
        {"date": "2024-01-04", "value": "5.24"},
    ]
}


def fred(
    routes: dict[str, Any], seen: list[httpx2.Request], key: str | None = "clave"
) -> tuple[FredProvider, MemoryRecorder]:
    recorder = MemoryRecorder()
    provider = FredProvider(
        api_key=key,
        limiter=RateLimiter(rate=1000, burst=1000),
        recorder=recorder,
        client=mock_client(routes, seen),
        sleep=lambda s: None,
    )
    return provider, recorder


def test_fred_descarta_faltantes_y_no_guarda_la_key() -> None:
    seen: list[httpx2.Request] = []
    provider, recorder = fred({"/series/observations": OBSERVATIONS, "/series": SERIES}, seen)

    data = provider.get_series("DTB3", start=date(2024, 1, 1))

    assert [(o.date, o.value) for o in data.observations] == [
        (date(2024, 1, 2), 5.25),
        (date(2024, 1, 4), 5.24),
    ]
    assert (data.title, data.units, data.frequency) == ("3-Month Treasury Bill", "Percent", "D")
    assert seen[1].url.params["observation_start"] == "2024-01-01"
    assert all(r.params["api_key"] == "***" for r in recorder.raws)


def test_fred_sin_key() -> None:
    seen: list[httpx2.Request] = []
    provider, _ = fred({}, seen, key=None)
    with pytest.raises(NotConfigured, match="FRED_API_KEY"):
        provider.get_series("DTB3")
    assert seen == []


def test_fred_serie_vacia_en_carga_inicial() -> None:
    seen: list[httpx2.Request] = []
    provider, _ = fred({"/series/observations": {"observations": []}, "/series": SERIES}, seen)
    with pytest.raises(EmptyData):
        provider.get_series("DTB3")
