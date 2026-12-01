"""Proveedores falsos y cliente de pruebas para la API (sin llamadas reales)."""

import zlib
from collections.abc import Iterator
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
    FilingRef,
    MacroObservationIn,
    MacroSeriesData,
    PriceBar,
    PriceHistory,
    ProfileIn,
    TickerEntry,
)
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

    def get_history(
        self, symbol: str, start: date | None = None, *, instrument_id: int | None = None
    ) -> PriceHistory:
        self.calls.append((symbol, start))
        if self.fail or symbol in self.unknown:
            raise EmptyData(self.name, f"sin precios para {symbol}")
        return synthetic_history(symbol, self.last_day, start)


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


class Fakes:
    def __init__(self) -> None:
        self.prices = FakePrices()
        self.sec = FakeSec()
        self.macro = FakeMacro()
        self.finnhub = FakeFinnhub()
        self.now = NOW

    def providers(self) -> Providers:
        return Providers(
            prices=ProviderChain("precios", [self.prices]),
            fundamentals=ProviderChain("fundamentales", [self.sec]),
            macro=ProviderChain("macro", [self.macro]),
            profile=ProviderChain("perfil", [self.finnhub]),
            peers=ProviderChain("pares", [self.finnhub]),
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
