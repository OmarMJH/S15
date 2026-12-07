"""Fundamentales point-in-time (3.3): lo que se sabía en cada fecha, no lo que se sabe hoy."""

from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CompanyProfile, CorporateAction, FundamentalsPit, Instrument, RawResponse
from app.db.upsert import upsert
from app.normalization.xbrl import normalize
from app.services import pit
from tests.normalization.factsbuilder import Facts, sec_payload

REVENUE = {2022: [100, 110, 120, 130], 2023: [140, 150, 160, 170]}


def company(amendment: bool = False) -> Facts:
    """Ingresos y utilidad trimestrales de 2022 y 2023 (10-Q) con su 10-K.

    Cada filing se presenta 35 días después del cierre del periodo (Q3 2023: 4-nov-2023).
    Con `amendment`, un 10-Q/A del 15-dic-2023 corrige los ingresos de Q3 2023 de 160 a 155.
    """
    f = Facts()
    for year, rev in REVENUE.items():
        start = date(year, 1, 1)
        ends = [date(year, 3, 31), date(year, 6, 30), date(year, 9, 30), date(year, 12, 31)]
        for tag, factor in (("Revenues", 1.0), ("NetIncomeLoss", 0.1)):
            values = [v * factor for v in rev]
            f.quarters(tag, start, ends[:3], values[:3])
            f.add(tag, ends[3], sum(values), start=start, form="10-K")
    if amendment:
        f.add(
            "Revenues",
            date(2023, 9, 30),
            155,
            start=date(2023, 7, 1),
            form="10-Q/A",
            filed=date(2023, 12, 15),
        )
    return f


def state_at(facts: Facts, day: date) -> dict | None:  # type: ignore[type-arg]
    built = pit.facts_until(facts.build(), day)
    return pit.build_state(normalize(built, "1231").rows, sic="3571")


def test_fechas_de_filing_y_hechos_hasta_una_fecha() -> None:
    facts = company(amendment=True).build()

    dates = pit.filing_dates(facts)

    assert dates[0] == date(2022, 5, 5)  # Q1 2022 + 35 días
    assert date(2023, 12, 15) in dates  # la enmienda también cambia lo conocido
    assert dates[-1] == date(2024, 2, 4)  # 10-K de 2023
    until = pit.facts_until(facts, date(2022, 8, 4))
    revenues = until.facts["us-gaap"]["Revenues"]["USD"]
    assert [f.end for f in revenues] == [date(2022, 3, 31), date(2022, 6, 30)]


def test_cada_fecha_usa_lo_presentado_hasta_entonces() -> None:
    facts = company(amendment=True)

    assert state_at(facts, date(2022, 11, 3)) is None  # todavía no hay 4 trimestres
    before_q3 = state_at(facts, date(2023, 11, 3))
    after_q3 = state_at(facts, date(2023, 11, 4))
    amended = state_at(facts, date(2023, 12, 15))

    assert before_q3 is not None
    assert after_q3 is not None
    assert amended is not None
    assert before_q3["ttm"]["period_end"] == "2023-06-30"
    assert before_q3["ttm"]["values"]["revenue"] == 120 + 130 + 140 + 150
    # El 10-Q de Q3 con su valor original; la corrección todavía no se conocía.
    assert after_q3["ttm"]["period_end"] == "2023-09-30"
    assert after_q3["ttm"]["values"]["revenue"] == 130 + 140 + 150 + 160
    assert after_q3["ttm"]["filed"] == "2023-11-04"
    assert amended["ttm"]["values"]["revenue"] == 130 + 140 + 150 + 155
    # Hoy (todos los hechos) se ve la cifra corregida.
    today = normalize(company(amendment=True).build(), "1231").table("TTM")
    assert today[date(2023, 9, 30)]["revenue"] == 575


def test_estado_guarda_lo_que_usa_el_snapshot() -> None:
    state = state_at(company(), date(2024, 2, 4))
    assert state is not None

    inputs = pit.inputs_from_state(state)

    assert inputs.period_end == date(2023, 12, 31)
    assert inputs.ttm.latest()["revenue"] == sum(REVENUE[2023])
    assert inputs.metrics_ttm[date(2023, 12, 31)]["net_margin"].value == pytest.approx(0.1)
    (fy_end,) = [d for d in inputs.metrics_fy if d == max(inputs.metrics_fy)]
    assert fy_end == date(2023, 12, 31)
    assert "revenue_growth" in inputs.metrics_fy[fy_end]  # del último año van todas
    assert inputs.piotroski.value is None  # sin balance no hay F-Score
    assert inputs.piotroski.na_reason


def test_historial_usa_el_ultimo_filing_anterior_a_la_fecha() -> None:
    states = [pit.PitState(date(2023, 5, 5), date(2023, 3, 31), {})]
    states.append(pit.PitState(date(2023, 8, 4), date(2023, 6, 30), {}))
    history = pit.PitHistory(states)

    assert history.state_on(date(2023, 5, 5)) is None  # el mismo día todavía no se usa
    assert history.state_on(date(2023, 5, 6)) == states[0]
    assert history.state_on(date(2023, 8, 4)) == states[0]
    assert history.state_on(date(2030, 1, 1)) == states[1]
    assert history.inputs_on(date(2023, 9, 1)) == (None, states[1])  # estado vacío: sin TTM


# --- Con base de datos -------------------------------------------------------------------


def stock(session: Session, facts: Facts, filer_type: str = "10-K") -> Instrument:
    upsert(session, Instrument, [{"symbol": "PIT", "type": "stock", "cik": 1, "name": "Pit"}])
    inst = session.scalars(select(Instrument).where(Instrument.symbol == "PIT")).one()
    upsert(
        session,
        CompanyProfile,
        [
            {
                "instrument_id": inst.id,
                "sic": "3571",
                "fiscal_year_end": "1231",
                "filer_type": filer_type,
                "source": "sec_edgar",
            }
        ],
    )
    session.add(
        RawResponse(
            provider="sec_edgar",
            endpoint="companyfacts",
            params={},
            instrument_id=inst.id,
            status=200,
            payload=sec_payload(facts.build()),
        )
    )
    session.flush()
    return inst


@pytest.mark.db
def test_refresh_calcula_solo_lo_que_falta(db_session: Session) -> None:
    facts = company(amendment=True)
    inst = stock(db_session, facts)
    dates = pit.filing_dates(facts.build())

    first = pit.refresh(db_session, inst)
    again = pit.refresh(db_session, inst)

    assert (first.computed, first.reason, again.computed) == (len(dates), None, 0)
    history = pit.load_history(db_session, inst.id)
    assert [s.filed for s in history.states] == dates
    inputs, state = history.inputs_on(date(2023, 12, 1))
    assert state is not None
    assert state.filed == date(2023, 11, 4)
    assert inputs is not None
    assert inputs.ttm.latest()["revenue"] == 580


@pytest.mark.db
def test_un_split_nuevo_recalcula_todo(db_session: Session) -> None:
    inst = stock(db_session, company())
    pit.refresh(db_session, inst)
    upsert(
        db_session,
        CorporateAction,
        [
            {
                "instrument_id": inst.id,
                "date": date(2024, 6, 10),
                "type": "split",
                "value": 10.0,
                "source": "yfinance",
            }
        ],
    )

    assert not pit.load_history(db_session, inst.id)  # versión vieja: no se usa
    redone = pit.refresh(db_session, inst)

    assert redone.computed == len(pit.filing_dates(company().build()))
    versions = set(db_session.scalars(select(FundamentalsPit.version)))
    assert versions == {pit.pit_version([(date(2024, 6, 10), 10.0)])}


@pytest.mark.db
def test_sin_fundamentales_explica_por_que(db_session: Session) -> None:
    inst = stock(db_session, company(), filer_type="20-F")
    assert pit.refresh(db_session, inst).reason == "no disponibles (reporta 20-F)"
    inst.type = "etf"
    assert pit.refresh(db_session, inst).reason == "Los ETF no tienen estados financieros"
