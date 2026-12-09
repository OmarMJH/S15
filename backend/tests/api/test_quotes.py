"""Cotizaciones intradía de la lista: job, barras de 15 min, foto con la barra provisional,
preferencia, vistas Día y Semana y API.

Martes 4-mar-2025 (EST = UTC-5). La lista se arma el lunes con el cierre del lunes.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.market_calendar import sessions
from app.db.models import Instrument, IntradayBar, IntradayQuote, PriceDaily
from app.providers.schemas import IntradayBarIn, IntradayIn, QuoteIn
from app.services import app_settings, quotes
from app.services.intraday import slots_for
from app.services.snapshot import load_context
from app.worker.jobs import INTRADAY_QUOTES, PRICES_AND_MACRO
from app.worker.runner import pending_slot, run_pending
from tests.api.conftest import Fakes
from tests.worker.helpers import Clock

pytestmark = pytest.mark.db


FIFTEEN = timedelta(minutes=15)


def et(day: int, hour: int, minute: int = 0, second: int = 0, *, month: int = 3) -> datetime:
    return datetime(2025, month, day, hour, minute, second, tzinfo=UTC) + timedelta(hours=5)


def session_bars(month: int, day: int, closes: list[float]) -> list[IntradayBarIn]:
    """Barras de 15 min desde la apertura (9:30) con esos cierres."""
    start = et(day, 9, 30, month=month)
    return [
        IntradayBarIn(ts=start + i * FIFTEEN, open=c, high=c, low=c, close=c, volume=1_000)
        for i, c in enumerate(closes)
    ]


def intraday(
    price: float,
    quote_at: datetime,
    bars: list[IntradayBarIn],
    *,
    open: float | None = None,
    high: float | None = None,
    low: float | None = None,
    volume: int | None = None,
) -> IntradayIn:
    quote = QuoteIn(
        symbol="DEMO", price=price, quote_at=quote_at, open=open, high=high, low=low, volume=volume
    )
    return IntradayIn(symbol="DEMO", quote=quote, bars=bars)


def count(session: Session, model: type[IntradayBar] | type[IntradayQuote]) -> int:
    return session.scalar(select(func.count()).select_from(model)) or 0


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


def close_on(session: Session, day: date) -> float:
    close = session.scalar(select(PriceDaily.close).where(PriceDaily.date == day))
    assert close is not None
    return close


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
    tuesday = [close * (1 + r) for r in (0.005, 0.01, 0.0, -0.005, 0.01, 0.02)]  # 9:30-10:45
    fakes.prices.intraday["DEMO"] = intraday(
        close * 1.02,
        et(4, 10, 59, 30),
        [*session_bars(3, 3, [close] * 26), *session_bars(3, 4, tuesday)],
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
    assert count(db_session, IntradayBar) == 26 + 6  # la misma consulta trae las barras

    # En la misma hora no se repite.
    clock.advance(minutes=20)
    assert run_pending(db_session, providers, [INTRADAY_QUOTES], clock) == []
    assert fakes.prices.intraday_calls == ["DEMO"]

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
    # La de las 16:05 quedó pendiente: con el cierre guardado solo completa las barras del día
    # (las últimas son de las 11:05) y la lista sigue con el cierre.
    (late,) = run_pending(db_session, providers, [INTRADAY_QUOTES], clock)
    assert late.stats == {"fresh": 0, "updated": 1, "failed": 0}
    assert fakes.prices.intraday_calls == ["DEMO", "DEMO"]
    assert demo_item(client)["quote_at"] is None


def test_antes_de_la_primera_operacion_no_cambia_nada(
    client: TestClient, fakes: Fakes, db_session: Session
) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    _, close = last_close(db_session, "DEMO")
    # Martes 9:50: el proveedor todavía repite el cierre del lunes.
    fakes.prices.intraday["DEMO"] = intraday(close, et(3, 16), session_bars(3, 3, [close] * 26))
    clock = Clock(et(4, 9, 50))
    fakes.now = clock.now

    (run,) = run_pending(db_session, fakes.providers(), [INTRADAY_QUOTES], clock)

    assert run.stats == {"fresh": 1, "updated": 0, "failed": 0}
    assert count(db_session, IntradayQuote) == 0
    assert count(db_session, IntradayBar) == 26  # las barras sí se guardan
    assert demo_item(client)["quote_at"] is None


def test_con_el_cierre_publicado_trae_el_cierre_en_vez_de_cotizar(
    client: TestClient, fakes: Fakes, db_session: Session
) -> None:
    """WSL se abre a las 17:00: la de las 16:05 quedó pendiente y el cierre ya se publicó."""
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    _, close = last_close(db_session, "DEMO")
    fakes.prices.last_day = date(2025, 3, 4)
    fakes.prices.intraday["DEMO"] = intraday(close, et(4, 16), session_bars(3, 4, [close] * 26))
    clock = Clock(et(4, 17))
    fakes.now = clock.now
    providers = fakes.providers()

    (run,) = run_pending(db_session, providers, [INTRADAY_QUOTES], clock)

    assert (run.scheduled_for, run.stats) == (et(4, 16, 5), {"fresh": 0, "updated": 1, "failed": 0})
    item = demo_item(client)
    assert (item["as_of"], item["quote_at"]) == ("2025-03-04", None)
    assert item["values"]["price"] == pytest.approx(last_close(db_session, "DEMO")[1])  # type: ignore[index]
    # Una consulta para las barras del día, pero la cotización no se usa.
    assert fakes.prices.intraday_calls == ["DEMO"]
    assert (count(db_session, IntradayQuote), count(db_session, IntradayBar)) == (0, 26)

    # Con las barras descargadas después del cierre, el día ya está completo.
    inst = db_session.scalars(select(Instrument).where(Instrument.symbol == "DEMO")).one()
    later = et(4, 17, 10)
    again = quotes.refresh_quote(
        db_session, providers, inst, later, load_context(db_session, later)
    )
    assert again.status == "fresh"
    assert fakes.prices.intraday_calls == ["DEMO"]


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


def test_vistas_dia_y_semana(client: TestClient, fakes: Fakes, db_session: Session) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    _, close = last_close(db_session, "DEMO")
    week = [(2, 26), (2, 27), (2, 28), (3, 3)]
    earlier = [b for month, day in week for b in session_bars(month, day, [close] * 26)]
    tuesday = [close * 1.01, close * 1.02]  # 9:30 y 9:45 (en curso)
    fakes.prices.intraday["DEMO"] = intraday(
        close * 1.02, et(4, 9, 59), [*earlier, *session_bars(3, 4, tuesday)]
    )
    clock = Clock(et(4, 10, 0, 20))
    fakes.now = clock.now
    run_pending(db_session, fakes.providers(), [INTRADAY_QUOTES], clock)

    day = client.get("/api/watchlist/intraday", params={"range": "1D"}).json()

    assert day["sessions"] == [
        {"day": "2025-03-04", "open": "2025-03-04T14:30:00Z", "close": "2025-03-04T21:00:00Z"}
    ]
    assert (len(day["slots"]), day["slots"][0], day["slots"][-1]) == (
        26,
        "2025-03-04T14:30:00Z",
        "2025-03-04T20:45:00Z",
    )
    (demo,) = day["series"]
    assert demo["prices"][:2] == pytest.approx(tuesday)
    assert demo["prices"][2:] == [None] * 24  # lo que falta de la sesión
    assert demo["reference"] == pytest.approx(close)
    assert demo["last"] == pytest.approx(close * 1.02)  # el precio de la lista
    assert demo["change"] == pytest.approx(demo_item(client)["values"]["change_1d"])  # type: ignore[index]
    assert (day["base_day"], day["live"], day["bar_minutes"]) == ("2025-03-03", True, 15)
    assert datetime.fromisoformat(day["updated_at"]) == clock.now

    week_view = client.get("/api/watchlist/intraday", params={"range": "1S"}).json()

    days = ["2025-02-26", "2025-02-27", "2025-02-28", "2025-03-03", "2025-03-04"]
    assert [s["day"] for s in week_view["sessions"]] == days
    assert len(week_view["slots"]) == 5 * 26
    (demo,) = week_view["series"]
    assert demo["prices"][: 4 * 26] == pytest.approx([close] * 4 * 26)
    assert week_view["base_day"] == "2025-02-25"
    reference = close_on(db_session, date(2025, 2, 25))
    assert demo["reference"] == pytest.approx(reference)
    assert demo["change"] == pytest.approx(close * 1.02 / reference - 1)


def test_vistas_sin_barras(client: TestClient) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})

    body = client.get("/api/watchlist/intraday").json()

    assert (body["range"], body["sessions"], body["slots"]) == ("1D", [], [])
    assert body["series"] == [
        {"ticker": "DEMO", "reference": None, "prices": [], "last": None, "change": None}
    ]
    assert (body["updated_at"], body["live"]) == (None, False)
    assert client.get("/api/watchlist/intraday", params={"range": "1M"}).status_code == 422


def test_rejilla_de_15_min_con_cierre_anticipado() -> None:
    # Viernes después de Acción de Gracias: NYSE cierra a las 13:00.
    friday = sessions(date(2025, 11, 28), date(2025, 11, 28))
    slots = slots_for(friday)
    assert (len(slots), slots[0].hour, slots[-1].hour, slots[-1].minute) == (14, 9, 12, 45)


def test_ficha_en_1d_y_1s_con_barras_de_15_min(
    client: TestClient, fakes: Fakes, db_session: Session
) -> None:
    """Cualquier ticker (no hace falta que esté en la lista), al ritmo de las cotizaciones."""
    url = "/api/companies/DEMO/prices"
    assert client.get(url, params={"range": "1A"}).status_code == 200
    _, close = last_close(db_session, "DEMO")
    week = [(2, 26), (2, 27), (2, 28), (3, 3)]
    earlier = [b for month, day in week for b in session_bars(month, day, [close] * 26)]
    tuesday = [close * (1 + r / 100) for r in range(1, 7)]  # 9:30-10:45
    fakes.prices.intraday["DEMO"] = intraday(
        close, et(4, 10, 59), [*earlier, *session_bars(3, 4, tuesday)]
    )
    fakes.now = et(4, 11, 5)

    day = client.get(url, params={"range": "1D", "indicators": ["sma_20", "rsi_14"]}).json()

    assert (day["range"], day["bar_minutes"], day["adjusted"]) == ("1D", 15, False)
    assert [b["close"] for b in day["bars"]] == pytest.approx(tuesday)
    assert (day["bars"][0]["date"], day["bars"][0]["time"]) == (
        "2025-03-04",
        "2025-03-04T14:30:00Z",
    )
    # Los indicadores calientan con las sesiones anteriores guardadas.
    assert len(day["indicators"]["sma_20"]) == 6
    assert None not in day["indicators"]["sma_20"]
    assert "quotes" in [s["dataset"] for s in day["sources"]]
    assert {b["volume"] for b in day["bars"]} == {None}  # el de 15 min no es confiable
    assert fakes.prices.intraday_calls == ["DEMO"]

    # Dentro de la misma hora no se vuelve a pedir; la semana sale de lo guardado.
    week_view = client.get(url, params={"range": "1S", "indicators": []}).json()
    assert len(week_view["bars"]) == 4 * 26 + 6
    assert week_view["bars"][0]["time"] == "2025-02-26T14:30:00Z"
    assert fakes.prices.intraday_calls == ["DEMO"]

    # Pasado el horario de las 12:00, la ficha trae las barras nuevas.
    fakes.now = et(4, 12, 1)
    client.get(url, params={"range": "1D", "indicators": []})
    assert fakes.prices.intraday_calls == ["DEMO", "DEMO"]


def test_ficha_en_1d_sin_barras(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/prices", params={"range": "1D"}).json()

    assert (body["bars"], body["indicators"], body["bar_minutes"]) == ([], {}, 15)
    assert any(w.startswith("Barras de 15 min:") for w in body["warnings"])
    assert body["signals"]["rows"]  # las señales siguen con datos diarios
