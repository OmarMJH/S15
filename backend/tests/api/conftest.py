"""Proveedores falsos y cliente de pruebas para la API (sin llamadas reales)."""

import zlib
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_now
from app.db.session import get_session
from app.main import create_app
from app.providers.base import EmptyData, NotConfigured, NotFound, ProviderChain
from app.providers.registry import Providers, get_providers
from app.providers.schemas import (
    CompanyFacts,
    CompanySubmissions,
    CorporateActionIn,
    EarningsEventIn,
    EarningsSurpriseIn,
    EstimateIn,
    FilingRef,
    HolderIn,
    InsiderTransactionIn,
    IntradayIn,
    MacroObservationIn,
    MacroSeriesData,
    NewsIn,
    OwnershipIn,
    PriceBar,
    PriceHistory,
    PriceTargetIn,
    ProfileIn,
    QuoteInfoIn,
    RecommendationIn,
    RosterIn,
    ShortInterestIn,
    TickerEntry,
)
from app.services.sentiment import Classification, SentimentUnavailable
from tests.normalization.factsbuilder import Facts

# Lunes 3-mar-2025, 17:00 ET: ya cerró y se publicó la sesión del día.
NOW = datetime(2025, 3, 3, 22, 0, tzinfo=UTC)
FIRST_DAY = date(2018, 1, 2)


def _business_days(start: date, end: date) -> list[date]:
    return [d.date() for d in pd.bdate_range(start, end)]


def synthetic_history(symbol: str, last_day: date, start: date | None = None) -> PriceHistory:
    rng = np.random.default_rng(zlib.crc32(symbol.encode()))
    days = _business_days(FIRST_DAY, last_day)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.012, len(days))))
    bars, actions = [], []
    for day, c in zip(days, close, strict=True):
        if start is not None and day < start:
            continue
        c = float(c)
        bars.append(
            PriceBar(
                date=day,
                open=c * 0.995,
                high=c * 1.01,
                low=c * 0.99,
                close=c,
                adj_close=c * 0.98,
                volume=1_000_000,
            )
        )
        if day.month in (2, 5, 8, 11) and day.day <= 7 and day.weekday() == 0:
            actions.append(CorporateActionIn(date=day, type="dividend", value=0.25))
    return PriceHistory(symbol=symbol, bars=bars, actions=actions)


class FakePrices:
    name = "yfinance"

    def __init__(self) -> None:
        self.calls: list[tuple[str, date | None]] = []
        self.last_day = NOW.date()
        self.fail = False
        self.unknown = {"NOEXISTE"}
        # Splits por ticker; los precios sintéticos ya se consideran ajustados.
        self.splits: dict[str, list[tuple[date, float]]] = {}
        # Cotización y barras de 15 min por ticker (job de cotizaciones).
        self.intraday: dict[str, IntradayIn] = {}
        self.intraday_calls: list[str] = []

    def get_history(
        self, symbol: str, start: date | None = None, *, instrument_id: int | None = None
    ) -> PriceHistory:
        self.calls.append((symbol, start))
        if self.fail or symbol in self.unknown:
            raise EmptyData(self.name, f"sin precios para {symbol}")
        history = synthetic_history(symbol, self.last_day, start)
        splits = [
            CorporateActionIn(date=day, type="split", value=factor)
            for day, factor in self.splits.get(symbol, [])
            if start is None or day >= start
        ]
        return history.model_copy(update={"actions": [*history.actions, *splits]})

    def get_intraday(self, symbol: str) -> IntradayIn:
        self.intraday_calls.append(symbol)
        if self.fail or symbol not in self.intraday:
            raise EmptyData(self.name, f"sin cotización para {symbol}")
        return self.intraday[symbol]


def demo_facts() -> CompanyFacts:
    """Empresa con 10-Q y 10-K completos de 2019 a 2024 que crece 10 % al año."""
    f = Facts()
    for year in range(2019, 2025):
        g = 1.1 ** (year - 2019)
        start = date(year, 1, 1)
        ends = [date(year, 3, 31), date(year, 6, 30), date(year, 9, 30), date(year, 12, 31)]
        rev = [100 * g, 105 * g, 110 * g, 125 * g]

        def income(
            tag: str,
            values: list[float],
            unit: str = "USD",
            start: date = start,
            ends: list[date] = ends,
        ) -> None:
            f.quarters(tag, start, ends[:3], values[:3], unit=unit)
            f.add(tag, ends[3], sum(values), start=start, form="10-K", unit=unit)

        def cash(
            tag: str, values: list[float], start: date = start, ends: list[date] = ends
        ) -> None:
            f.ytd(tag, start, ends, list(np.cumsum(values)))

        income("Revenues", rev)
        income("CostOfRevenue", [0.6 * x for x in rev])
        income("OperatingIncomeLoss", [0.2 * x for x in rev])
        income(
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            [0.19 * x for x in rev],
        )
        income("IncomeTaxExpenseBenefit", [0.04 * x for x in rev])
        income("NetIncomeLoss", [0.15 * x for x in rev])
        income("InterestExpense", [0.01 * x for x in rev])
        income("EarningsPerShareDiluted", [0.015 * x for x in rev], unit="USD/shares")
        f.quarters(
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            start,
            ends[:3],
            [10, 10, 10],
            unit="shares",
        )
        f.add(
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            ends[3],
            10,
            start=start,
            form="10-K",
            unit="shares",
        )
        cash("NetCashProvidedByUsedInOperatingActivities", [0.22 * x for x in rev])
        cash("DepreciationDepletionAndAmortization", [0.05 * x for x in rev])
        cash("PaymentsToAcquirePropertyPlantAndEquipment", [0.05 * x for x in rev])
        cash("PaymentsOfDividends", [0.03 * x for x in rev])
        cash("PaymentsForRepurchaseOfCommonStock", [0.04 * x for x in rev])
        for tag, base in (
            ("Assets", 1000),
            ("Liabilities", 600),
            ("StockholdersEquity", 400),
            ("AssetsCurrent", 300),
            ("LiabilitiesCurrent", 200),
            ("CashAndCashEquivalentsAtCarryingValue", 100),
            ("LongTermDebtNoncurrent", 200),
            ("InventoryNet", 50),
            ("AccountsReceivableNetCurrent", 60),
            ("AccountsPayableCurrent", 40),
            ("RetainedEarningsAccumulatedDeficit", 250),
            ("PropertyPlantAndEquipmentNet", 400),
        ):
            f.instants(tag, ends, [base * g] * 4)
    return f.build()


def _submissions(
    cik: int, name: str, form: str, filed: date = date(2025, 2, 1)
) -> CompanySubmissions:
    return CompanySubmissions(
        cik=cik,
        name=name,
        tickers=[],
        exchanges=["Nasdaq"],
        sic="3571",
        sic_description="Electronic Computers",
        fiscal_year_end="1231",
        website=None,
        filings=[
            FilingRef(
                accession="x",
                form=form,
                filing_date=filed,
                report_date=date(2024, 12, 31),
            )
        ],
    )


class FakeSec:
    name = "sec_edgar"

    def __init__(self) -> None:
        self.configured = True
        self.facts_calls = 0
        self.submissions_calls = 0
        self.latest_filing = date(2025, 2, 1)  # fecha del último 10-K de DEMO

    def _check(self) -> None:
        if not self.configured:
            raise NotConfigured(
                self.name, "falta SEC_USER_AGENT en .env (la SEC exige nombre y correo)"
            )

    def get_ticker_catalog(self) -> list[TickerEntry]:
        self._check()
        return [
            TickerEntry(ticker="DEMO", cik=1, name="Demo Corp", exchange="Nasdaq"),
            TickerEntry(ticker="FRGN", cik=2, name="Foreign Semiconductor ADR", exchange="NYSE"),
            TickerEntry(ticker="DEMOX", cik=3, name="Demox Holdings", exchange="NYSE"),
        ]

    def get_submissions(self, cik: int, *, instrument_id: int | None = None) -> CompanySubmissions:
        self._check()
        self.submissions_calls += 1
        if cik == 1:
            return _submissions(1, "Demo Corp", "10-K", self.latest_filing)
        if cik == 2:
            return _submissions(2, "Foreign Semiconductor ADR", "20-F")
        raise NotFound(self.name, f"CIK {cik}")

    def get_company_facts(self, cik: int, *, instrument_id: int | None = None) -> CompanyFacts:
        self._check()
        self.facts_calls += 1
        return demo_facts()


class FakeMacro:
    name = "fred"

    def __init__(self) -> None:
        self.calls: list[tuple[str, date | None]] = []
        self.configured = True
        self.fail = False

    def get_series(self, series_id: str, start: date | None = None) -> MacroSeriesData:
        self.calls.append((series_id, start))
        if not self.configured:
            raise NotConfigured(self.name, "falta FRED_API_KEY en .env")
        if self.fail:
            raise EmptyData(self.name, f"sin datos de {series_id}")
        days = _business_days(start or FIRST_DAY, NOW.date())
        return MacroSeriesData(
            series_id=series_id,
            title="3-Month Treasury Bill",
            units="Percent",
            frequency="D",
            observations=[MacroObservationIn(date=d, value=4.0) for d in days],
        )


class FakeFinnhub:
    """Perfil y pares. DEMO es de "Media" (Comunicaciones aunque su SIC diga computadoras)."""

    name = "finnhub"

    def __init__(self) -> None:
        self.configured = True
        self.profile_calls: list[str] = []
        self.peer_calls: list[str] = []
        self.industries = {"DEMO": "Media", "OTRO": "Retail"}
        self.peers = {"DEMO": ["OTRO", "FRGN", "NOEXISTE"]}
        self.calls: dict[str, int] = {}
        self.insider_since: list[date] = []
        self.extra_news: list[tuple[str, datetime, str]] = []

    def _check(self) -> None:
        if not self.configured:
            raise NotConfigured(self.name, "falta FINNHUB_API_KEY en .env")

    def get_profile(self, symbol: str, *, instrument_id: int | None = None) -> ProfileIn:
        self._check()
        self.profile_calls.append(symbol)
        if symbol not in self.industries:
            raise EmptyData(self.name, f"sin perfil para {symbol}")
        return ProfileIn(name=f"{symbol} Inc", industry=self.industries[symbol], country="US")

    def get_peers(self, symbol: str, *, instrument_id: int | None = None) -> list[str]:
        self._check()
        self.peer_calls.append(symbol)
        return list(self.peers.get(symbol, []))

    # --- 2.6: solo DEMO tiene datos ---

    def _count(self, endpoint: str) -> None:
        self._check()
        self.calls[endpoint] = self.calls.get(endpoint, 0) + 1

    def get_recommendations(
        self, symbol: str, *, instrument_id: int | None = None
    ) -> list[RecommendationIn]:
        self._count("recommendation")
        if symbol != "DEMO":
            return []
        return [
            RecommendationIn(
                period=date(2025, 2, 1), strong_buy=5, buy=10, hold=8, sell=1, strong_sell=0
            ),
            RecommendationIn(
                period=date(2025, 3, 1), strong_buy=6, buy=11, hold=7, sell=1, strong_sell=0
            ),
        ]

    def get_earnings_surprises(
        self, symbol: str, *, instrument_id: int | None = None
    ) -> list[EarningsSurpriseIn]:
        self._count("earnings")
        if symbol != "DEMO":
            return []
        return [
            EarningsSurpriseIn(
                period_end=date(2024, 9, 30),
                fiscal_year=2024,
                fiscal_quarter=3,
                eps_actual=1.10,
                eps_estimate=1.00,
                surprise_pct=10.0,
            ),
            EarningsSurpriseIn(
                period_end=date(2024, 12, 31),
                fiscal_year=2024,
                fiscal_quarter=4,
                eps_actual=1.20,
                eps_estimate=1.25,
                surprise_pct=-4.0,
            ),
        ]

    def get_earnings_calendar(
        self, symbol: str, start: date, end: date, *, instrument_id: int | None = None
    ) -> list[EarningsEventIn]:
        self._count("calendar")
        if symbol != "DEMO":
            return []
        return [
            EarningsEventIn(
                date=date(2025, 2, 1),
                hour="amc",
                fiscal_year=2024,
                fiscal_quarter=4,
                eps_estimate=1.25,
                eps_actual=1.20,
            ),
            EarningsEventIn(
                date=date(2025, 4, 30),
                hour="bmo",
                fiscal_year=2025,
                fiscal_quarter=1,
                eps_estimate=1.30,
            ),
        ]

    def get_insider_transactions(
        self, symbol: str, since: date, *, instrument_id: int | None = None
    ) -> list[InsiderTransactionIn]:
        self._count("insiders")
        self.insider_since.append(since)
        if symbol != "DEMO":
            return []
        return [
            InsiderTransactionIn(
                id="1:a",
                name="Pérez Ana",
                filing_date=date(2025, 2, 20),
                transaction_date=date(2025, 2, 18),
                code="S",
                shares=-1000,
                price=150.0,
                shares_after=9000,
            ),
            InsiderTransactionIn(
                id="2:b",
                name="Ruiz Luis",
                filing_date=date(2025, 1, 10),
                transaction_date=date(2025, 1, 8),
                code="P",
                shares=500,
                price=100.0,
                shares_after=2500,
            ),
            InsiderTransactionIn(  # línea repetida del mismo Formulario 4
                id="1:a",
                name="Pérez Ana",
                filing_date=date(2025, 2, 20),
                transaction_date=date(2025, 2, 18),
                code="S",
                shares=-1000,
                price=150.0,
                shares_after=9000,
            ),
            InsiderTransactionIn(
                id="3:c",
                name="Pérez Ana",
                filing_date=date(2025, 1, 5),
                transaction_date=date(2025, 1, 3),
                code="M",
                shares=2000,
                price=20.0,
                shares_after=10000,
                derivative=True,
            ),
        ]

    def get_company_news(
        self, symbol: str, start: date, end: date, *, instrument_id: int | None = None
    ) -> list[NewsIn]:
        self._count("news")
        if symbol != "DEMO":
            return []
        extra = [
            NewsIn(url=url, published_at=at, headline=headline, publisher="Yahoo")
            for url, at, headline in self.extra_news
        ]
        return [
            *extra,
            NewsIn(
                url="https://n/1",
                published_at=datetime(2025, 3, 1, 14, tzinfo=UTC),
                headline="Demo sube",
                publisher="Reuters",
                summary="Resumen",
            ),
            NewsIn(
                url="https://n/2",
                published_at=datetime(2025, 2, 20, 9, tzinfo=UTC),
                headline="Demo reporta",
                publisher=None,
            ),
        ]


class FakeYahooAnalysis:
    """Precio objetivo, estimados, short interest, dividendos e institucionales de DEMO."""

    name = "yfinance"

    def __init__(self) -> None:
        self.calls: dict[str, int] = {}

    def _count(self, endpoint: str, symbol: str) -> None:
        self.calls[endpoint] = self.calls.get(endpoint, 0) + 1
        if symbol != "DEMO":
            raise EmptyData(self.name, f"sin datos de {symbol}")

    def get_quote_info(self, symbol: str, *, instrument_id: int | None = None) -> QuoteInfoIn:
        self._count("info", symbol)
        return QuoteInfoIn(
            price_target=PriceTargetIn(low=90.0, mean=120.0, median=118.0, high=150.0, analysts=20),
            short_interest=[
                ShortInterestIn(
                    settlement_date=date(2025, 2, 14),
                    short_shares=2e6,
                    pct_float=0.021,
                    days_to_cover=1.8,
                ),
                ShortInterestIn(
                    settlement_date=date(2025, 1, 15),
                    short_shares=1.5e6,
                    pct_float=None,
                    days_to_cover=None,
                ),
            ],
            ex_dividend=date(2025, 5, 5),
            dividend_payment=date(2025, 5, 15),
            last_dividend=0.25,
        )

    def get_estimates(self, symbol: str, *, instrument_id: int | None = None) -> list[EstimateIn]:
        self._count("estimates", symbol)
        return [
            EstimateIn(period="+1y", eps_avg=5.5, eps_analysts=18, revenue_avg=2.3e9),
            EstimateIn(
                period="0q",
                eps_avg=1.3,
                eps_low=1.2,
                eps_high=1.4,
                eps_analysts=15,
                trend={"current": 1.3, "7d": 1.3, "30d": 1.28, "60d": 1.25, "90d": 1.2},
                revisions={"up_7d": 2, "up_30d": 4, "down_7d": 0, "down_30d": 1},
            ),
        ]

    def get_ownership(self, symbol: str, *, instrument_id: int | None = None) -> OwnershipIn:
        self._count("holders", symbol)
        return OwnershipIn(
            insiders_pct=0.02,
            institutions_pct=0.65,
            institutions_float_pct=0.66,
            institutions_count=1500,
            holders=[
                HolderIn(
                    holder="Vanguard",
                    report_date=date(2024, 12, 31),
                    shares=8e6,
                    value=9e8,
                    pct_held=0.08,
                    pct_change=0.01,
                ),
                HolderIn(
                    holder="BlackRock",
                    report_date=date(2024, 12, 31),
                    shares=7e6,
                    value=8e8,
                    pct_held=0.07,
                    pct_change=-0.02,
                ),
            ],
            roster=[RosterIn(name="PÉREZ ANA", position="Chief Financial Officer")],
        )


class FakeSentiment:
    """Califica por palabras clave, sin el modelo real (en CI no se descarga)."""

    name = "modelo de prueba"
    version = "prueba@1"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.unavailable: str | None = None

    def classify(self, texts: Sequence[str]) -> list[Classification]:
        if self.unavailable:
            raise SentimentUnavailable(self.unavailable)
        self.calls.append(list(texts))
        out = []
        for text in texts:
            lower = text.lower()
            if any(w in lower for w in ("sube", "beats", "surge")):
                label, score = "positiva", 0.8
            elif any(w in lower for w in ("cae", "falls", "tumble")):
                label, score = "negativa", -0.7
            else:
                label, score = "neutral", 0.05
            out.append(Classification(label, score, {label: 0.9}))  # type: ignore[arg-type]
        return out


class Fakes:
    def __init__(self) -> None:
        self.prices = FakePrices()
        self.sec = FakeSec()
        self.macro = FakeMacro()
        self.finnhub = FakeFinnhub()
        self.yahoo = FakeYahooAnalysis()
        self.sentiment = FakeSentiment()
        self.now = NOW

    def providers(self) -> Providers:
        return Providers(
            prices=ProviderChain("precios", [self.prices]),
            fundamentals=ProviderChain("fundamentales", [self.sec]),
            macro=ProviderChain("macro", [self.macro]),
            profile=ProviderChain("perfil", [self.finnhub]),
            peers=ProviderChain("pares", [self.finnhub]),
            analysts=ProviderChain("analistas", [self.finnhub]),
            events=ProviderChain("eventos", [self.finnhub]),
            insiders=ProviderChain("insiders", [self.finnhub]),
            news=ProviderChain("noticias", [self.finnhub]),
            estimates=ProviderChain("estimados", [self.yahoo]),
            ownership=ProviderChain("propiedad", [self.yahoo]),
            sentiment=self.sentiment,
        )

    def advance(self, days: int) -> None:
        self.now += timedelta(days=days)


@pytest.fixture
def fakes() -> Fakes:
    return Fakes()


@pytest.fixture
def client(db_session: Session, fakes: Fakes) -> Iterator[TestClient]:
    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_providers] = fakes.providers
    app.dependency_overrides[get_now] = lambda: fakes.now
    with TestClient(app) as test_client:
        yield test_client
