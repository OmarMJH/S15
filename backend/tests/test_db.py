from datetime import date

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, func, inspect, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import DataFreshness, Instrument, PriceDaily, XbrlFact
from app.db.upsert import upsert
from tests.conftest import alembic_config

MVP_TABLES = {
    "ticker_catalog",
    "instruments",
    "company_profiles",
    "prices_daily",
    "corporate_actions",
    "xbrl_facts",
    "financials",
    "fundamental_metrics",
    "macro_series",
    "macro_observations",
    "raw_responses",
    "api_calls",
    "data_freshness",
    "data_issues",
}

pytestmark = pytest.mark.db


def test_migracion_sube_y_baja(migrated_engine: Engine) -> None:
    cfg = alembic_config()
    assert set(inspect(migrated_engine).get_table_names()) >= MVP_TABLES

    command.downgrade(cfg, "base")
    assert not MVP_TABLES & set(inspect(migrated_engine).get_table_names())

    command.upgrade(cfg, "head")
    assert set(inspect(migrated_engine).get_table_names()) >= MVP_TABLES


def test_modelos_coinciden_con_la_migracion(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"Los modelos y las migraciones difieren: {diff}"


def _instrument(session: Session, symbol: str = "TEST") -> int:
    upsert(session, Instrument, [{"symbol": symbol, "type": "stock", "name": "Prueba"}])
    return session.scalars(select(Instrument.id).where(Instrument.symbol == symbol)).one()


def test_upsert_de_precios_es_idempotente(db_session: Session) -> None:
    iid = _instrument(db_session)
    row = {
        "instrument_id": iid,
        "date": date(2026, 11, 20),
        "open": 10.0,
        "high": 11.0,
        "low": 9.5,
        "close": 10.5,
        "adj_close": 10.4,
        "volume": 1000,
        "source": "yfinance",
    }

    upsert(db_session, PriceDaily, [row])
    upsert(db_session, PriceDaily, [{**row, "close": 10.7, "adj_close": 10.6}])

    prices = db_session.scalars(select(PriceDaily).where(PriceDaily.instrument_id == iid)).all()
    assert len(prices) == 1
    assert prices[0].close == 10.7
    assert prices[0].adj_close == 10.6


def test_upsert_xbrl_con_period_start_nulo_no_duplica(db_session: Session) -> None:
    iid = _instrument(db_session)
    fact = {
        "instrument_id": iid,
        "taxonomy": "us-gaap",
        "tag": "Assets",
        "unit": "USD",
        "period_start": None,  # saldo de balance
        "period_end": date(2026, 9, 30),
        "accession": "0000000000-26-000001",
        "value": 1_000.0,
        "form": "10-Q",
        "filed": date(2026, 10, 30),
        "fy": 2026,
        "fp": "Q3",
        "frame": None,
    }

    upsert(db_session, XbrlFact, [fact], constraint="uq_xbrl_facts_natural_key")
    upsert(
        db_session, XbrlFact, [{**fact, "value": 1_001.0}], constraint="uq_xbrl_facts_natural_key"
    )

    facts = db_session.scalars(select(XbrlFact).where(XbrlFact.instrument_id == iid)).all()
    assert len(facts) == 1
    assert facts[0].value == 1_001.0


def test_frescura_global_sin_instrumento_no_duplica(db_session: Session) -> None:
    row = {"instrument_id": None, "dataset": "macro:DTB3", "source": "fred"}

    upsert(db_session, DataFreshness, [row], constraint="uq_data_freshness_natural_key")
    upsert(
        db_session,
        DataFreshness,
        [{**row, "last_error": "timeout"}],
        constraint="uq_data_freshness_natural_key",
    )

    count = db_session.scalar(
        select(func.count()).select_from(DataFreshness).where(DataFreshness.dataset == "macro:DTB3")
    )
    assert count == 1


def test_upsert_parte_en_lotes_grandes(db_session: Session) -> None:
    iid = _instrument(db_session)
    rows = [
        {
            "instrument_id": iid,
            "date": date.fromordinal(date(2000, 1, 1).toordinal() + i),
            "close": float(i + 1),
            "adj_close": float(i + 1),
            "source": "yfinance",
        }
        for i in range(15_000)  # 15 000 × 5 columnas > límite de 65 535 parámetros
    ]

    assert upsert(db_session, PriceDaily, rows) == 15_000
    count = db_session.scalar(
        select(func.count()).select_from(PriceDaily).where(PriceDaily.instrument_id == iid)
    )
    assert count == 15_000


def test_upsert_vacio_no_hace_nada(db_session: Session) -> None:
    assert upsert(db_session, PriceDaily, []) == 0
