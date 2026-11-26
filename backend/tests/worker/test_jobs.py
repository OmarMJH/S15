"""Job de precios y macro con proveedores falsos: cuenta exactamente qué se pide."""

from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session

from app.services import freshness
from app.worker.jobs import PRICES_AND_MACRO, prices_and_macro
from app.worker.runner import JobContext, run_pending
from tests.api.conftest import Fakes
from tests.worker.helpers import FRIDAY_SLOT, THURSDAY, THURSDAY_SLOT, WEDNESDAY_SLOT, Clock

pytestmark = pytest.mark.db


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Reloj compartido por el worker y `data_freshness`."""
    clock = Clock(FRIDAY_SLOT + timedelta(minutes=1))
    monkeypatch.setattr(freshness, "_now", clock)
    return clock


def test_wsl_cerrado_varios_dias_descarga_una_sola_vez(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.last_day = date(2025, 2, 28)
    providers = fakes.providers()

    # Viernes: carga inicial del benchmark y de la tasa libre de riesgo.
    (friday,) = run_pending(db_session, providers, [PRICES_AND_MACRO], clock)
    assert friday.status == "success"
    assert friday.stats == {"fresh": 0, "updated": 2, "failed": 0, "not_configured": 0}
    assert fakes.prices.calls == [("SPY", None)]
    assert [s for s, _ in fakes.macro.calls] == ["DTB3"]

    # WSL cerrado lunes, martes y miércoles; se abre el jueves a las 10:00 ET.
    fakes.prices.calls.clear()
    fakes.macro.calls.clear()
    fakes.prices.last_day = date(2025, 3, 5)
    clock.now = THURSDAY

    (recovery,) = run_pending(db_session, providers, [PRICES_AND_MACRO], clock)
    assert recovery.scheduled_for == WEDNESDAY_SLOT
    assert recovery.stats["updated"] == 2
    assert fakes.prices.calls == [("SPY", date(2025, 2, 28) - timedelta(days=15))]
    assert len(fakes.macro.calls) == 1

    # Los ciclos de cada minuto ya no piden nada.
    for _ in range(5):
        clock.advance(minutes=1)
        assert run_pending(db_session, providers, [PRICES_AND_MACRO], clock) == []
    assert len(fakes.prices.calls) == 1
    assert len(fakes.macro.calls) == 1


def test_lo_que_ya_esta_al_dia_no_se_pide(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.last_day = date(2025, 3, 6)
    providers = fakes.providers()
    clock.now = THURSDAY_SLOT - timedelta(minutes=5)  # 18:25 ET, ya se publicó el cierre
    ctx = JobContext(now=clock.now, slot=WEDNESDAY_SLOT)
    assert prices_and_macro(db_session, providers, ctx).stats["updated"] == 2
    fakes.prices.calls.clear()
    fakes.macro.calls.clear()

    # A las 18:30 toca el horario de hoy, pero los datos ya están al día.
    clock.now = THURSDAY_SLOT + timedelta(minutes=1)
    (run,) = run_pending(db_session, providers, [PRICES_AND_MACRO], clock)

    assert run.stats == {"fresh": 1, "updated": 1, "failed": 0, "not_configured": 0}
    assert fakes.prices.calls == []
    # La tasa se revisó antes del horario de hoy, así que se vuelve a pedir.
    assert len(fakes.macro.calls) == 1


def test_sin_fred_no_cuenta_como_falla(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.last_day = date(2025, 2, 28)
    fakes.macro.configured = False

    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "success"
    assert run.stats["not_configured"] == 1


def test_si_todo_falla_queda_en_error(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.fail = True
    fakes.macro.fail = True

    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "error"
    assert run.stats["failed"] == 2
    assert run.error is not None
    assert run.error.startswith("SPY: No se pudieron obtener precios de SPY")
    assert "DTB3: sin datos de DTB3" in run.error


def test_si_falla_una_parte_queda_parcial(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.last_day = date(2025, 2, 28)
    fakes.macro.fail = True

    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "partial"
    assert run.stats == {"fresh": 0, "updated": 1, "failed": 1, "not_configured": 0}
