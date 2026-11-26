from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db.models import JobRun
from app.providers.registry import Providers
from app.worker.runner import Job, JobContext, JobOutcome, run_pending, tick, worker_lock
from app.worker.schedule import TradingDays
from tests.api.conftest import Fakes
from tests.worker.helpers import (
    FRIDAY_SLOT,
    THURSDAY,
    THURSDAY_SLOT,
    WEDNESDAY_SLOT,
    Clock,
)

pytestmark = pytest.mark.db

SCHEDULE = TradingDays(time(18, 30))
FRIDAY_RUN = FRIDAY_SLOT + timedelta(minutes=1)


class FakeJob:
    """Job de prueba que registra cada horario que cubre y responde lo que se le indique."""

    def __init__(self, outcome: JobOutcome | Exception) -> None:
        self.outcome = outcome
        self.slots: list[datetime] = []
        self.job = Job("prueba", SCHEDULE, self)

    def __call__(self, session: Session, providers: Providers, ctx: JobContext) -> JobOutcome:
        self.slots.append(ctx.slot)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def _seed(session: Session, started_at: datetime, status: str = "success") -> JobRun:
    run = JobRun(
        job="prueba",
        scheduled_for=started_at - timedelta(minutes=1),
        started_at=started_at,
        finished_at=None if status == "running" else started_at + timedelta(minutes=1),
        status=status,
        stats={},
    )
    session.add(run)
    session.commit()
    return run


@pytest.fixture
def providers() -> Providers:
    return Fakes().providers()


def test_varios_horarios_perdidos_corren_una_sola_vez(
    db_session: Session, providers: Providers
) -> None:
    _seed(db_session, FRIDAY_RUN)
    fake = FakeJob(JobOutcome("success", {"updated": 1}))
    clock = Clock(THURSDAY)

    runs = run_pending(db_session, providers, [fake.job], clock)

    assert fake.slots == [WEDNESDAY_SLOT]
    assert [(r.status, r.scheduled_for, r.stats) for r in runs] == [
        ("success", WEDNESDAY_SLOT, {"updated": 1})
    ]

    # Los ciclos siguientes (cada minuto) ya no lo repiten.
    for _ in range(3):
        clock.advance(minutes=1)
        assert run_pending(db_session, providers, [fake.job], clock) == []
    assert fake.slots == [WEDNESDAY_SLOT]

    # El horario de hoy sí corre.
    clock.now = THURSDAY_SLOT + timedelta(seconds=30)
    run_pending(db_session, providers, [fake.job], clock)
    assert fake.slots == [WEDNESDAY_SLOT, THURSDAY_SLOT]


def test_primera_vez_corre_el_ultimo_horario(db_session: Session, providers: Providers) -> None:
    fake = FakeJob(JobOutcome("success"))
    run_pending(db_session, providers, [fake.job], Clock(THURSDAY))
    assert fake.slots == [WEDNESDAY_SLOT]


def test_error_se_reintenta_cada_30_min_hasta_3_veces(
    db_session: Session, providers: Providers
) -> None:
    fake = FakeJob(RuntimeError("sin red"))
    clock = Clock(THURSDAY)

    (first,) = run_pending(db_session, providers, [fake.job], clock)
    assert first.status == "error"
    assert first.error == "RuntimeError: sin red"
    assert first.finished_at == THURSDAY

    clock.advance(minutes=10)
    assert run_pending(db_session, providers, [fake.job], clock) == []
    for _ in range(2):
        clock.advance(minutes=30)
        assert len(run_pending(db_session, providers, [fake.job], clock)) == 1
    clock.advance(minutes=30)
    assert run_pending(db_session, providers, [fake.job], clock) == []
    assert fake.slots == [WEDNESDAY_SLOT] * 3

    # En el siguiente horario vuelve a intentarlo.
    clock.now = THURSDAY_SLOT
    assert len(run_pending(db_session, providers, [fake.job], clock)) == 1


def test_parcial_no_se_reintenta(db_session: Session, providers: Providers) -> None:
    fake = FakeJob(JobOutcome("partial", {"failed": 1}, "XYZ: sin datos"))
    clock = Clock(THURSDAY)

    (run,) = run_pending(db_session, providers, [fake.job], clock)
    assert (run.status, run.error) == ("partial", "XYZ: sin datos")

    clock.advance(hours=2)
    assert run_pending(db_session, providers, [fake.job], clock) == []


def test_ejecucion_cortada_se_marca_y_se_reintenta(
    db_session: Session, providers: Providers
) -> None:
    # WSL se cerró a la mitad del job del miércoles.
    stale = _seed(db_session, WEDNESDAY_SLOT + timedelta(minutes=1), status="running")
    fake = FakeJob(JobOutcome("success"))

    (run,) = run_pending(db_session, providers, [fake.job], Clock(THURSDAY))

    db_session.refresh(stale)
    assert stale.status == "interrupted"
    assert stale.finished_at == THURSDAY
    assert run.status == "success"
    assert fake.slots == [WEDNESDAY_SLOT]


def test_candado_impide_dos_workers(migrated_engine: Engine) -> None:
    with migrated_engine.connect() as first, migrated_engine.connect() as second:
        with worker_lock(first) as got_first:
            assert got_first
            with worker_lock(second) as got_second:
                assert not got_second
        with worker_lock(second) as got_again:
            assert got_again


def test_tick_sin_candado_no_corre_nada(
    migrated_engine: Engine, db_session: Session, providers: Providers
) -> None:
    fake = FakeJob(JobOutcome("success"))
    with migrated_engine.connect() as other, migrated_engine.connect() as mine:
        with worker_lock(other):
            assert tick(mine, db_session, providers, [fake.job], Clock(THURSDAY)) == []
        assert len(tick(mine, db_session, providers, [fake.job], Clock(THURSDAY))) == 1
    assert fake.slots == [WEDNESDAY_SLOT]
    assert db_session.scalars(select(JobRun.status)).all() == ["success"]
