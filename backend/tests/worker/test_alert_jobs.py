"""Alertas dentro de los jobs: se revisan al final, se mandan por Telegram y una falla no
deshace los datos (3.2)."""

import json
from datetime import UTC, date, datetime
from typing import Any

import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AlertEvent
from app.services import alerts, freshness, telegram
from app.services.telegram import Telegram
from app.worker.jobs import FILINGS, PRICES_AND_MACRO
from app.worker.runner import run_pending
from tests.api.conftest import Fakes, synthetic_history
from tests.worker.helpers import Clock

pytestmark = pytest.mark.db

MONDAY_5PM = datetime(2025, 3, 3, 22, 0, tzinfo=UTC)
WEDNESDAY_10AM = datetime(2025, 3, 5, 15, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def solo_lo_basico(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.worker import jobs

    monkeypatch.setattr(jobs, "MARKET_SYMBOLS", [])
    monkeypatch.setattr(jobs, "ALL_SERIES", ["DTB3"])


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock(MONDAY_5PM)
    monkeypatch.setattr(freshness, "_now", clock)
    return clock


class Bot:
    """Telegram falso: guarda los textos o responde con error."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.texts: list[str] = []
        self.error: str | None = None
        monkeypatch.setattr(telegram, "from_settings", self.client)

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        if self.error:
            return httpx2.Response(400, json={"ok": False, "description": self.error})
        self.texts.append(json.loads(request.content)["text"])
        return httpx2.Response(200, json={"ok": True})

    def client(self, settings: Any, client: Any = None) -> Telegram:
        return Telegram(
            "1:x", "42", client=httpx2.Client(transport=httpx2.MockTransport(self.handler))
        )


def _rule_that_crosses_on_tuesday(session: Session, fakes: Fakes, now: datetime) -> str:
    """Alerta de precio de DEMO (fuera de la lista) con el nivel entre el cierre del lunes y el
    del martes, del lado hacia donde se mueve."""
    bars = synthetic_history("DEMO", date(2025, 3, 4)).bars
    monday, tuesday = bars[-2].close, bars[-1].close
    direction = "above" if tuesday > monday else "below"
    draft = alerts.clean(
        kind="price",
        scope="ticker",
        symbol="DEMO",
        direction=direction,
        level=round((monday + tuesday) / 2, 2),
    )
    alerts.save_rule(session, fakes.providers(), draft, now)
    return direction


def test_el_job_de_precios_avisa_y_manda_un_mensaje(
    db_session: Session, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot = Bot(monkeypatch)
    fakes = Fakes()
    direction = _rule_that_crosses_on_tuesday(db_session, fakes, clock.now)
    assert db_session.scalars(select(AlertEvent)).all() == []  # línea base
    fakes.prices.calls.clear()

    fakes.prices.last_day = date(2025, 3, 4)
    clock.now = WEDNESDAY_10AM
    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "success"
    assert run.stats["alerts"] == 1
    # DEMO no está en la lista: entra al job por tener una alerta propia.
    assert sorted(s for s, _ in fakes.prices.calls) == ["DEMO", "SPY"]
    (event,) = db_session.scalars(select(AlertEvent)).all()
    assert event.date == date(2025, 3, 4)
    side = "arriba" if direction == "above" else "abajo"
    assert event.message.startswith("DEMO cerró en $")
    assert f", {side} de $" in event.message
    assert bot.texts == [f"S15 · 1 alerta nueva\n\n• 4 mar 2025: {event.message}"]
    assert event.notified_at == WEDNESDAY_10AM

    # El siguiente job revisa de nuevo, pero no hay nada nuevo que mandar.
    (filings,) = run_pending(db_session, fakes.providers(), [FILINGS], clock)
    assert filings.stats["alerts"] == 0
    assert len(bot.texts) == 1


def test_si_telegram_falla_el_job_queda_parcial(
    db_session: Session, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    bot = Bot(monkeypatch)
    bot.error = "Bad Request: chat not found"
    fakes = Fakes()
    _rule_that_crosses_on_tuesday(db_session, fakes, clock.now)

    fakes.prices.last_day = date(2025, 3, 4)
    clock.now = WEDNESDAY_10AM
    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "partial"
    assert run.error == "Telegram: Telegram respondió 400: Bad Request: chat not found"
    (event,) = db_session.scalars(select(AlertEvent)).all()  # el aviso sí queda en la app
    assert event.notified_at is None


def test_una_falla_de_las_alertas_no_deshace_los_datos(
    db_session: Session, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    Bot(monkeypatch)
    fakes = Fakes()
    _rule_that_crosses_on_tuesday(db_session, fakes, clock.now)

    def broken(*args: Any, **kwargs: Any) -> alerts.Evaluation:
        raise RuntimeError("falla inesperada")

    monkeypatch.setattr(alerts, "evaluate", broken)
    fakes.prices.last_day = date(2025, 3, 4)
    clock.now = WEDNESDAY_10AM
    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "partial"
    assert run.error == "Alertas: falló la revisión (ver los logs del worker)"
    assert run.stats["updated"] == 3  # SPY, DEMO y DTB3 quedaron guardados
