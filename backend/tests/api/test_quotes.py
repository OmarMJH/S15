"""Cotizaciones intradía de la lista: job, foto con la barra provisional, preferencia y API.

Martes 4-mar-2025 (EST = UTC-5). La lista se arma el lunes con el cierre del lunes.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Instrument, IntradayQuote, PriceDaily
from app.providers.schemas import QuoteIn
from app.services import app_settings
from app.worker.jobs import INTRADAY_QUOTES, PRICES_AND_MACRO
from app.worker.runner import pending_slot, run_pending
from tests.api.conftest import Fakes
from tests.worker.helpers import Clock

pytestmark = pytest.mark.db


def et(day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2025, 3, day, hour, minute, second, tzinfo=UTC) + timedelta(hours=5)


@pytest.fixture(autouse=True)
def solo_lo_basico(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.worker import jobs

    monkeypatch.setattr(jobs, "MARKET_SYMBOLS", [])
    monkeypatch.setattr(jobs, "ALL_SERIES", ["DTB3"])


def last_close(session: Session, symbol: str) -> tuple[date, float]:
    inst = session.scalars(select(Instrument).where(Instrument.symbol == symbol)).one()
    row = session.execute(
        select(PriceDaily.date, PriceDaily.close)
        .where(PriceDaily.instrument_id == inst.id)
        .order_by(PriceDaily.date.desc())
        .limit(1)
    ).one()
    return row.date, row.close


def demo_item(client: TestClient) -> dict[str, object]:
    (item,) = client.get("/api/watchlist").json()["items"]
    assert isinstance(item, dict)
    return item


def test_cotiza_la_lista_y_el_cierre_la_reemplaza(
    client: TestClient, fakes: Fakes, db_session: Session
) -> None:
    assert client.post("/api/watchlist", json={"ticker": "DEMO"}).status_code == 201
    monday, close = last_close(db_session, "DEMO")
    assert monday == date(2025, 3, 3)
    fakes.prices.quotes["DEMO"] = QuoteIn(
        symbol="DEMO",
        price=close * 1.02,
        quote_at=et(4, 10, 59, 30),
        open=close,
        high=close * 1.03,
        low=close * 0.99,
        volume=400_000,
    )
    providers = fakes.providers()
    clock = Clock(et(4, 11, 5))
    fakes.now = clock.now

    # Martes 11:05: corre la de las 11:00 y la lista muestra el precio del momento.
    (run,) = run_pending(db_session, providers, [INTRADAY_QUOTES], clock)
    assert (run.status, run.scheduled_for) == ("success", et(4, 11))
    assert run.stats == {"fresh": 0, "updated": 1, "failed": 0}
    item = demo_item(client)
    assert item["as_of"] == "2025-03-04"
    assert item["quote_at"] == "2025-03-04T15:59:30Z"
    values = item["values"]
    assert isinstance(values, dict)
    assert values["price"] == pytest.approx(close * 1.02)
    assert values["change_1d"] == pytest.approx(0.02)
    assert values["pe"] is not None  # los múltiplos van al precio del momento
    # El dashboard toma el mismo precio; `prices_daily` sigue con el cierre del lunes.
    (mover,) = client.get("/api/market").json()["gainers"]
    assert mover["change_1d"] == pytest.approx(0.02)
    assert last_close(db_session, "DEMO")[0] == monday

    # En la misma hora no se repite.
    clock.advance(minutes=20)
    assert run_pending(db_session, providers, [INTRADAY_QUOTES], clock) == []
    assert fakes.prices.quote_calls == ["DEMO"]

    # 18:31: el job de precios guarda el cierre del martes y manda sobre la cotización.
    fakes.prices.last_day = date(2025, 3, 4)
    clock.now = et(4, 18, 31)
    fakes.now = clock.now
    (prices,) = run_pending(db_session, providers, [PRICES_AND_MACRO], clock)
    assert prices.status == "success"
    item = demo_item(client)
    tuesday, tuesday_close = last_close(db_session, "DEMO")
    assert tuesday == date(2025, 3, 4)
    assert (item["as_of"], item["quote_at"]) == ("2025-03-04", None)
    assert item["values"]["price"] == pytest.approx(tuesday_close)  # type: ignore[index]
    # La de las 16:05 quedó pendiente, pero con el cierre guardado no pide nada.
    (late,) = run_pending(db_session, providers, [INTRADAY_QUOTES], clock)
    assert late.stats == {"fresh": 1, "updated": 0, "failed": 0}
    assert fakes.prices.quote_calls == ["DEMO"]


def test_antes_de_la_primera_operacion_no_cambia_nada(
    client: TestClient, fakes: Fakes, db_session: Session
) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    _, close = last_close(db_session, "DEMO")
    # Martes 9:50: el proveedor todavía repite el cierre del lunes.
    fakes.prices.quotes["DEMO"] = QuoteIn(symbol="DEMO", price=close, quote_at=et(3, 16))
    clock = Clock(et(4, 9, 50))
    fakes.now = clock.now

    (run,) = run_pending(db_session, fakes.providers(), [INTRADAY_QUOTES], clock)

    assert run.stats == {"fresh": 1, "updated": 0, "failed": 0}
    assert db_session.scalar(select(func.count()).select_from(IntradayQuote)) == 0
    assert demo_item(client)["quote_at"] is None


def test_con_el_cierre_publicado_trae_el_cierre_en_vez_de_cotizar(
    client: TestClient, fakes: Fakes, db_session: Session
) -> None:
    """WSL se abre a las 17:00: la de las 16:05 quedó pendiente y el cierre ya se publicó."""
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    fakes.prices.last_day = date(2025, 3, 4)
    clock = Clock(et(4, 17))
    fakes.now = clock.now

    (run,) = run_pending(db_session, fakes.providers(), [INTRADAY_QUOTES], clock)

    assert (run.scheduled_for, run.stats) == (et(4, 16, 5), {"fresh": 0, "updated": 1, "failed": 0})
    assert fakes.prices.quote_calls == []
    item = demo_item(client)
    assert (item["as_of"], item["quote_at"]) == ("2025-03-04", None)
    assert item["values"]["price"] == pytest.approx(last_close(db_session, "DEMO")[1])  # type: ignore[index]


def test_falla_de_la_cotizacion_deja_el_cierre(
    client: TestClient, fakes: Fakes, db_session: Session
) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    clock = Clock(et(4, 11, 5))
    fakes.now = clock.now

    (run,) = run_pending(db_session, fakes.providers(), [INTRADAY_QUOTES], clock)

    assert run.status == "error"
    assert run.error is not None
    assert run.error.startswith("DEMO: cotización:")
    assert demo_item(client)["as_of"] == "2025-03-03"


def test_con_el_mercado_abierto_no_se_guarda_la_barra_del_dia(
    client: TestClient, fakes: Fakes, db_session: Session
) -> None:
    # Martes 11:05: Yahoo ya trae la barra del martes, pero todavía no es un cierre.
    fakes.prices.last_day = date(2025, 3, 4)
    fakes.now = et(4, 11, 5)

    assert client.post("/api/watchlist", json={"ticker": "DEMO"}).status_code == 201

    assert last_close(db_session, "DEMO")[0] == date(2025, 3, 3)


def test_intervalo_elegible(client: TestClient, db_session: Session) -> None:
    body = client.get("/api/jobs/quotes").json()
    # Lunes 17:00: mercado cerrado; la siguiente, el martes a las 10:00.
    assert body == {
        "interval_minutes": 60,
        "options": [15, 30, 60, 120, 0],
        "default_minutes": 60,
        "market_open": False,
        "next_slot": "2025-03-04T15:00:00Z",
    }

    body = client.put("/api/jobs/quotes", json={"interval_minutes": 15}).json()
    assert (body["interval_minutes"], body["next_slot"]) == (15, "2025-03-04T14:45:00Z")
    jobs = {j["job"]: j for j in client.get("/api/jobs").json()["jobs"]}
    assert jobs["cotizaciones"]["schedule"] == "cada 15 min en horario de NYSE"
    assert pending_slot(db_session, INTRADAY_QUOTES, et(4, 11, 20)) == et(4, 11, 15)

    assert client.put("/api/jobs/quotes", json={"interval_minutes": 7}).status_code == 422
    assert app_settings.quote_interval(db_session) == 15

    body = client.put("/api/jobs/quotes", json={"interval_minutes": 0}).json()
    assert (body["interval_minutes"], body["next_slot"]) == (0, None)
    assert pending_slot(db_session, INTRADAY_QUOTES, et(4, 11, 20)) is None
    jobs = {j["job"]: j for j in client.get("/api/jobs").json()["jobs"]}
    assert jobs["cotizaciones"]["schedule"].startswith("solo con «Actualizar ahora»")
