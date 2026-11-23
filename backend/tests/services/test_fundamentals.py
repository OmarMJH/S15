from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    CompanyProfile,
    DataIssue,
    Financial,
    FundamentalMetric,
    Instrument,
    XbrlFact,
)
from app.db.upsert import upsert
from app.providers.base import ProviderChain
from app.providers.schemas import CompanyFacts, CompanySubmissions, FilingRef, TickerEntry
from app.services.freshness import get_freshness
from app.services.fundamentals import is_financial_company, refresh_fundamentals
from tests.normalization.factsbuilder import Facts

pytestmark = pytest.mark.db

D = date
LAST_10K = D(2025, 2, 1)


def company_facts() -> CompanyFacts:
    f = Facts()
    for year, revenue, cogs, ni in (
        (2022, 400, 240, 40),
        (2023, 460, 270, 50),
        (2024, 600, 350, 90),
    ):
        start, end = D(year, 1, 1), D(year, 12, 31)
        f.add("Revenues", end, revenue, start=start, form="10-K")
        f.add("CostOfRevenue", end, cogs, start=start, form="10-K")
        f.add("NetIncomeLoss", end, ni, start=start, form="10-K")
        f.add("NetCashProvidedByUsedInOperatingActivities", end, ni + 30, start=start, form="10-K")
        f.add("Assets", end, 1000 + 100 * (year - 2022), form="10-K")
        f.add("Liabilities", end, 600, form="10-K")
        f.add("StockholdersEquity", end, 400 + 100 * (year - 2022), form="10-K")
    return f.build()


def submissions(
    form: str = "10-K", filed: date = LAST_10K, sic: str = "3571"
) -> CompanySubmissions:
    return CompanySubmissions(
        cik=1,
        name="Demo Corp",
        tickers=["DEMO"],
        exchanges=["Nasdaq"],
        sic=sic,
        sic_description="Electronic Computers",
        fiscal_year_end="1231",
        website=None,
        filings=[
            FilingRef(accession="1", form=form, filing_date=filed, report_date=D(2024, 12, 31))
        ],
    )


class FakeSec:
    name = "sec_edgar"

    def __init__(self, subs: CompanySubmissions, facts: CompanyFacts | None = None) -> None:
        self.subs = subs
        self.facts = facts or company_facts()
        self.facts_calls = 0

    def get_ticker_catalog(self) -> list[TickerEntry]:
        return []

    def get_submissions(self, cik: int, *, instrument_id: int | None = None) -> CompanySubmissions:
        return self.subs

    def get_company_facts(self, cik: int, *, instrument_id: int | None = None) -> CompanyFacts:
        self.facts_calls += 1
        return self.facts


def instrument(session: Session, cik: int | None = 1) -> Instrument:
    upsert(session, Instrument, [{"symbol": "DEMO", "type": "stock", "cik": cik}])
    return session.scalars(select(Instrument).where(Instrument.symbol == "DEMO")).one()


def metric(session: Session, inst: Instrument, name: str, end: date) -> FundamentalMetric:
    return session.scalars(
        select(FundamentalMetric).where(
            FundamentalMetric.instrument_id == inst.id,
            FundamentalMetric.metric == name,
            FundamentalMetric.period_type == "FY",
            FundamentalMetric.period_end == end,
        )
    ).one()


def test_carga_normaliza_y_calcula_metricas(db_session: Session) -> None:
    inst = instrument(db_session)
    sec = FakeSec(submissions())

    result = refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)

    assert result.status == "updated"
    assert result.rows > 0
    profile = db_session.get(CompanyProfile, inst.id)
    assert profile is not None
    assert (profile.sic, profile.fiscal_year_end, profile.filer_type) == ("3571", "1231", "10-K")
    assert (inst.name, inst.exchange) == ("Demo Corp", "Nasdaq")

    fy_revenue = db_session.scalars(
        select(Financial.value).where(
            Financial.instrument_id == inst.id,
            Financial.concept == "revenue",
            Financial.period_type == "FY",
            Financial.period_end == D(2024, 12, 31),
        )
    ).one()
    assert fy_revenue == 600
    assert db_session.scalar(
        select(func.count()).select_from(XbrlFact).where(XbrlFact.instrument_id == inst.id)
    )

    assert metric(db_session, inst, "revenue_growth", D(2024, 12, 31)).value == pytest.approx(
        600 / 460 - 1
    )
    assert metric(db_session, inst, "gross_margin", D(2024, 12, 31)).value == pytest.approx(
        250 / 600
    )
    assert metric(db_session, inst, "roe", D(2024, 12, 31)).value == pytest.approx(90 / 550)
    cagr = metric(db_session, inst, "revenue_cagr_3y", D(2024, 12, 31))
    assert (cagr.value, cagr.na_reason) == (None, "historia insuficiente")
    assert get_freshness(db_session, inst.id, "fundamentals") is not None


def test_sin_filing_nuevo_no_descarga_companyfacts(db_session: Session) -> None:
    inst = instrument(db_session)
    sec = FakeSec(submissions())
    chain = ProviderChain("fundamentales", [sec])
    refresh_fundamentals(db_session, chain, inst)

    sec.subs = submissions(filed=D(2025, 1, 15))  # no es más reciente que lo guardado
    result = refresh_fundamentals(db_session, chain, inst)

    assert result.status == "unchanged"
    assert sec.facts_calls == 1

    forced = refresh_fundamentals(db_session, chain, inst, force=True)
    assert forced.status == "updated"
    assert sec.facts_calls == 2


def test_emisor_20f_no_tiene_fundamentales(db_session: Session) -> None:
    inst = instrument(db_session)
    sec = FakeSec(submissions(form="20-F"))

    result = refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)

    assert (result.status, result.filer_type) == ("foreign", "20-F")
    assert sec.facts_calls == 0
    profile = db_session.get(CompanyProfile, inst.id)
    assert profile is not None
    assert profile.filer_type == "20-F"


def test_banco_tiene_ratios_que_no_aplican(db_session: Session) -> None:
    inst = instrument(db_session)
    sec = FakeSec(submissions(sic="6021"))  # banco nacional

    refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)

    gm = metric(db_session, inst, "gross_margin", D(2024, 12, 31))
    assert (gm.value, gm.na_reason) == (None, "no aplica a financieras")
    assert metric(db_session, inst, "roe", D(2024, 12, 31)).value is not None


def test_issues_de_normalizacion_quedan_registrados(db_session: Session) -> None:
    inst = instrument(db_session)
    f = Facts()
    f.add("Assets", D(2024, 12, 31), 1000, form="10-K")
    sec = FakeSec(submissions(), facts=f.build())

    refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)

    checks = db_session.scalars(
        select(DataIssue.check).where(DataIssue.instrument_id == inst.id)
    ).all()
    assert "concepto_sin_datos" in checks


def test_sin_cik(db_session: Session) -> None:
    inst = instrument(db_session, cik=None)
    result = refresh_fundamentals(db_session, ProviderChain("fundamentales", []), inst)
    assert result.status == "no_cik"


@pytest.mark.parametrize(
    ("sic", "expected"), [("6021", True), ("6798", True), ("3571", False), (None, False)]
)
def test_empresas_financieras_por_sic(sic: str | None, expected: bool) -> None:
    assert is_financial_company(sic) is expected


def test_usa_los_splits_guardados(db_session: Session) -> None:
    from app.db.models import CorporateAction

    inst = instrument(db_session)
    upsert(
        db_session,
        CorporateAction,
        [
            {
                "instrument_id": inst.id,
                "date": D(2025, 6, 1),
                "type": "split",
                "value": 2.0,
                "source": "x",
            }
        ],
    )
    f = Facts()
    f.add(
        "EarningsPerShareDiluted",
        D(2024, 12, 31),
        4.0,
        start=D(2024, 1, 1),
        form="10-K",
        unit="USD/shares",
        filed=D(2025, 2, 1),
    )
    sec = FakeSec(submissions(), facts=f.build())

    refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)

    eps = db_session.scalars(
        select(Financial.value).where(
            Financial.instrument_id == inst.id,
            Financial.concept == "eps_diluted",
            Financial.period_type == "FY",
        )
    ).one()
    assert eps == pytest.approx(2.0)
