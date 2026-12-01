import gzip
import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    CompanyProfile,
    DataIssue,
    Financial,
    FundamentalMetric,
    Instrument,
    RawResponse,
    XbrlFact,
)
from app.db.upsert import upsert
from app.providers.base import ProviderChain
from app.providers.schemas import CompanyFacts, CompanySubmissions, FilingRef, TickerEntry
from app.services import fundamentals
from app.services.freshness import get_freshness
from app.services.fundamentals import (
    NoRawData,
    load_predecessors,
    normalization_version,
    purge_fundamentals,
    refresh_fundamentals,
    renormalize,
    renormalize_if_stale,
)
from app.services.scores import is_financial_company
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


# --- CIKs anteriores (reorganización como holding) y reproceso -----------------------------


def holding_facts() -> tuple[Facts, Facts]:
    """CIK 1 (nuevo): solo un 10-Q de 2025. CIK 99 (anterior): los 10-K de 2023 y 2024."""
    new, old = Facts(), Facts()
    new.add("Revenues", D(2025, 3, 31), 160, start=D(2025, 1, 1), filed=D(2025, 5, 1))
    for year, revenue in ((2023, 460), (2024, 600)):
        old.add("Revenues", D(year, 12, 31), revenue, start=D(year, 1, 1), form="10-K")
    return new, old


class FakeSecByCik(FakeSec):
    def __init__(self, subs: CompanySubmissions, by_cik: dict[int, CompanyFacts]) -> None:
        super().__init__(subs)
        self.by_cik = by_cik
        self.ciks: list[int] = []

    def get_company_facts(self, cik: int, *, instrument_id: int | None = None) -> CompanyFacts:
        self.ciks.append(cik)
        return self.by_cik[cik]


def fy_revenue(session: Session, inst: Instrument) -> dict[date, float]:
    rows = session.execute(
        select(Financial.period_end, Financial.value).where(
            Financial.instrument_id == inst.id,
            Financial.concept == "revenue",
            Financial.period_type == "FY",
        )
    )
    return {row.period_end: row.value for row in rows}


def raw_payload(facts: Facts, cik: int) -> bytes:
    """`companyfacts` con el formato de la SEC, comprimido como en `raw_responses`."""
    body = {
        "cik": cik,
        "entityName": "Demo",
        "facts": {
            taxonomy: {tag: {"units": dict(units)} for tag, units in tags.items()}
            for taxonomy, tags in facts.data.items()
        },
    }
    return gzip.compress(json.dumps(body).encode())


def store_raw(session: Session, inst: Instrument, facts: Facts, cik: int) -> None:
    session.add(
        RawResponse(
            provider="sec_edgar",
            endpoint="companyfacts",
            params={},
            instrument_id=inst.id,
            status=200,
            payload=raw_payload(facts, cik),
        )
    )
    session.flush()


def test_mapa_de_predecesores_incluye_exxon() -> None:
    assert load_predecessors()[2115436] == (34088,)


def test_cik_anterior_completa_el_historial(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fundamentals, "load_predecessors", lambda: {1: (99,)})
    new, old = holding_facts()
    sec = FakeSecByCik(submissions(form="10-Q"), {1: new.build(cik=1), 99: old.build(cik=99)})
    inst = instrument(db_session)

    result = refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)

    assert sec.ciks == [1, 99]
    assert fy_revenue(db_session, inst) == {D(2023, 12, 31): 460, D(2024, 12, 31): 600}
    assert not [i for i in result.issues if i.check == "emisora_sucesora"]


def test_8k12b_reciente_sin_mapa_queda_registrado(db_session: Session) -> None:
    subs = submissions(form="10-Q")
    subs.filings.append(
        FilingRef(accession="2", form="8-K12B", filing_date=D(2024, 7, 1), report_date=None)
    )
    inst = instrument(db_session)

    refresh_fundamentals(db_session, ProviderChain("fundamentales", [FakeSec(subs)]), inst)

    issue = db_session.scalars(
        select(DataIssue).where(
            DataIssue.instrument_id == inst.id, DataIssue.check == "emisora_sucesora"
        )
    ).one()
    assert issue.details["filed"] == "2024-07-01"


def test_8k12b_de_hace_anios_no_avisa(db_session: Session) -> None:
    # Como Alphabet (2015): su historial propio ya cubre la ventana de la ficha.
    subs = submissions()
    subs.filings.append(
        FilingRef(accession="2", form="8-K12B", filing_date=D(2015, 10, 2), report_date=None)
    )
    inst = instrument(db_session)

    result = refresh_fundamentals(db_session, ProviderChain("fundamentales", [FakeSec(subs)]), inst)

    assert not [i for i in result.issues if i.check == "emisora_sucesora"]


def test_renormaliza_con_los_crudos_sin_llamar_a_la_sec(db_session: Session) -> None:
    inst = instrument(db_session)
    sec = FakeSec(submissions())
    refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)
    corrected = Facts()
    corrected.add("Revenues", D(2024, 12, 31), 777, start=D(2024, 1, 1), form="10-K")
    store_raw(db_session, inst, corrected, cik=1)

    result = renormalize(db_session, inst)

    assert result.status == "updated"
    assert sec.facts_calls == 1  # solo la carga inicial
    assert fy_revenue(db_session, inst) == {D(2024, 12, 31): 777}


def test_renormaliza_descarga_solo_el_predecesor_que_falta(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    new, old = holding_facts()
    inst = instrument(db_session)
    sec = FakeSecByCik(submissions(form="10-Q"), {1: new.build(cik=1), 99: old.build(cik=99)})
    refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)
    store_raw(db_session, inst, new, cik=1)
    sec.ciks.clear()
    # El CIK anterior se agrega al mapa después de la primera carga.
    monkeypatch.setattr(fundamentals, "load_predecessors", lambda: {1: (99,)})

    with pytest.raises(NoRawData, match="CIK 99"):
        renormalize(db_session, inst)
    renormalize(db_session, inst, ProviderChain("fundamentales", [sec]))

    assert sec.ciks == [99]
    assert fy_revenue(db_session, inst) == {D(2023, 12, 31): 460, D(2024, 12, 31): 600}


def test_renormalizar_sin_perfil_falla(db_session: Session) -> None:
    with pytest.raises(NoRawData, match="DEMO"):
        renormalize(db_session, instrument(db_session))


def test_renormalizar_extranjera_no_hace_nada(db_session: Session) -> None:
    inst = instrument(db_session)
    refresh_fundamentals(
        db_session, ProviderChain("fundamentales", [FakeSec(submissions(form="20-F"))]), inst
    )
    assert renormalize(db_session, inst).status == "foreign"


def test_avisos_de_la_normalizacion_anterior_se_resuelven(db_session: Session) -> None:
    inst = instrument(db_session)
    broken = Facts()
    broken.add("Revenues", D(2024, 12, 31), -5, start=D(2024, 1, 1), form="10-K")
    chain = ProviderChain("fundamentales", [FakeSec(submissions(), broken.build())])
    refresh_fundamentals(db_session, chain, inst)
    store_raw(
        db_session,
        inst,
        Facts().add("Revenues", D(2024, 12, 31), 5, start=D(2024, 1, 1), form="10-K"),
        cik=1,
    )

    renormalize(db_session, inst)

    open_checks = db_session.scalars(
        select(DataIssue.check).where(
            DataIssue.instrument_id == inst.id, DataIssue.resolved.is_(False)
        )
    ).all()
    assert "signo_inesperado" not in open_checks
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(DataIssue)
            .where(DataIssue.instrument_id == inst.id, DataIssue.check == "signo_inesperado")
        )
        == 1
    )


# --- Versión de la normalización ---------------------------------------------------------


def test_guarda_la_version_y_renormaliza_solo_si_cambia(db_session: Session) -> None:
    inst = instrument(db_session)
    sec = FakeSec(submissions())
    refresh_fundamentals(db_session, ProviderChain("fundamentales", [sec]), inst)
    profile = db_session.get(CompanyProfile, inst.id)
    assert profile is not None
    assert profile.normalization_version == normalization_version()
    corrected = Facts()
    corrected.add("Revenues", D(2024, 12, 31), 777, start=D(2024, 1, 1), form="10-K")
    store_raw(db_session, inst, corrected, cik=1)

    assert not renormalize_if_stale(db_session, inst)
    assert fy_revenue(db_session, inst)[D(2024, 12, 31)] == 600

    profile.normalization_version = "anterior"  # p. ej. cambió concepts.yaml
    assert renormalize_if_stale(db_session, inst)
    assert fy_revenue(db_session, inst) == {D(2024, 12, 31): 777}
    assert profile.normalization_version == normalization_version()
    assert sec.facts_calls == 1  # con la respuesta guardada, sin llamar a la SEC


def test_sin_respuesta_cruda_descarga_solo_si_hay_cadena(db_session: Session) -> None:
    inst = instrument(db_session)
    sec = FakeSec(submissions())
    chain = ProviderChain("fundamentales", [sec])
    refresh_fundamentals(db_session, chain, inst)  # FakeSec no guarda respuestas crudas
    profile = db_session.get(CompanyProfile, inst.id)
    assert profile is not None
    profile.normalization_version = None

    assert not renormalize_if_stale(db_session, inst)  # snapshot: sin llamadas
    assert renormalize_if_stale(db_session, inst, chain)
    assert sec.facts_calls == 2
    assert profile.normalization_version == normalization_version()


def test_no_renormaliza_etf_ni_extranjeras_ni_sin_datos(db_session: Session) -> None:
    inst = instrument(db_session)
    assert not renormalize_if_stale(db_session, inst)  # sin perfil
    refresh_fundamentals(
        db_session, ProviderChain("fundamentales", [FakeSec(submissions(form="20-F"))]), inst
    )
    assert not renormalize_if_stale(db_session, inst)


def test_la_version_cambia_con_el_mapa_de_conceptos(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    current = normalization_version()
    concepts = tmp_path / "concepts.yaml"
    concepts.write_text("revenue:\n  type: duration\n  tags: [Revenues]\n")
    monkeypatch.setattr(fundamentals, "CONCEPTS_FILE", concepts)
    normalization_version.cache_clear()
    try:
        assert normalization_version() != current
    finally:
        monkeypatch.undo()
        normalization_version.cache_clear()
    assert normalization_version() == current


def test_borrar_fundamentales_de_un_etf(db_session: Session) -> None:
    inst = instrument(db_session)
    refresh_fundamentals(db_session, ProviderChain("fundamentales", [FakeSec(submissions())]), inst)

    purge_fundamentals(db_session, inst.id)

    for model in (Financial, FundamentalMetric, XbrlFact):
        assert not db_session.scalar(
            select(func.count()).select_from(model).where(model.instrument_id == inst.id)
        )
    db_session.expire_all()
    assert db_session.get(CompanyProfile, inst.id) is None
    assert get_freshness(db_session, inst.id, "fundamentals") is None
