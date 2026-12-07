"""Ejecución de los jobs con recuperación y sin repeticiones (PLAN.md 2.3).

WSL se abre a mano (PLAN.md 6.3), así que lo normal es que al arrancar el worker haya horarios
que pasaron con todo apagado. Reglas:

- Un job está pendiente si su último horario (`Schedule.last_slot`) no tiene una ejecución
  terminada que haya empezado después. Varios horarios perdidos del mismo job (por ejemplo,
  WSL cerrado tres días) se cubren con **una sola** ejecución: los jobs descargan desde lo
  último guardado, no día por día.
- Si la ejecución falla por completo (`error`) o se corta (`interrupted`, por ejemplo al cerrar
  WSL a la mitad), se reintenta cada 30 min, hasta 3 intentos por horario.
- `partial` (fallaron algunos datos) no se reintenta: lo que falló se vuelve a pedir en el
  siguiente horario o al abrir la ficha.
- Un candado de Postgres impide que dos workers sobre la misma base corran a la vez.
- Dentro de cada job, lo que ya está al día no se vuelve a pedir (PLAN.md 3.7).
- "Actualizar ahora" deja una fila en `job_requests`; el worker la toma en su siguiente ciclo y
  corre los jobs marcados `manual`, antes que los programados. Como esas ejecuciones empiezan
  después del horario pendiente, también lo cubren y no se repiten.
"""

import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import Connection, func, select, update
from sqlalchemy.orm import Session

from app.core.memory import release_memory
from app.db.models import JobRequest, JobRun
from app.providers.registry import Providers
from app.worker.schedule import Schedule

log = logging.getLogger(__name__)

RETRY_DELAY = timedelta(minutes=30)
MAX_ATTEMPTS = 3
_DONE = ("success", "partial")
# Llave del candado de Postgres (pg_try_advisory_lock); es local a cada base.
LOCK_KEY = 0x5315_0001

Clock = Callable[[], datetime]


REFRESH_JOB = "actualizar"


@dataclass(frozen=True)
class JobContext:
    now: datetime
    slot: datetime  # horario que cubre esta ejecución (o la hora de la solicitud manual)
    manual: bool = False


@dataclass
class JobOutcome:
    status: Literal["success", "partial", "error"]
    stats: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


JobFunc = Callable[[Session, Providers, JobContext], JobOutcome]


@dataclass(frozen=True)
class Job:
    name: str
    schedule: Schedule
    run: JobFunc
    label: str = ""
    manual: bool = True  # lo incluye "Actualizar ahora"
    # Horario que depende de una preferencia guardada en la base (se lee en cada ciclo).
    schedule_from: Callable[[Session], Schedule] | None = None

    def schedule_for(self, session: Session) -> Schedule:
        return self.schedule if self.schedule_from is None else self.schedule_from(session)


def pending_slot(session: Session, job: Job, now: datetime) -> datetime | None:
    """Horario que falta correr, o `None` si el job está al día o debe esperar."""
    slot = job.schedule_for(session).last_slot(now)
    if slot is None:
        return None
    attempts = session.scalars(
        select(JobRun)
        .where(JobRun.job == job.name, JobRun.started_at >= slot)
        .order_by(JobRun.started_at.desc())
    ).all()
    if any(run.status in _DONE or run.status == "running" for run in attempts):
        return None
    if len(attempts) >= MAX_ATTEMPTS:
        return None
    if attempts and now - attempts[0].started_at < RETRY_DELAY:
        return None
    return slot


def mark_interrupted(session: Session, now: datetime) -> int:
    """Cierra las ejecuciones que quedaron `running` porque el worker se detuvo.

    Solo es seguro con el candado tomado: así ningún otro worker tiene un job en curso. Las
    solicitudes manuales que quedaron a medias también se cierran.
    """
    result = session.execute(
        update(JobRun)
        .where(JobRun.status == "running")
        .values(
            status="interrupted",
            finished_at=now,
            error="el worker se detuvo antes de terminar (por ejemplo, al cerrar WSL)",
        )
    )
    session.execute(
        update(JobRequest)
        .where(JobRequest.picked_at.is_not(None), JobRequest.done_at.is_(None))
        .values(done_at=now)
    )
    session.commit()
    count: int = result.rowcount  # type: ignore[attr-defined]
    if count:
        log.warning("ejecuciones interrumpidas", extra={"count": count})
    return count


def run_job(
    session: Session,
    providers: Providers,
    job: Job,
    slot: datetime,
    clock: Clock,
    *,
    request_id: int | None = None,
) -> JobRun:
    started = clock()
    run = JobRun(
        job=job.name,
        scheduled_for=slot,
        started_at=started,
        status="running",
        stats={},
        request_id=request_id,
    )
    session.add(run)
    session.commit()
    log.info(
        "job iniciado",
        extra={"job": job.name, "scheduled_for": slot.isoformat(), "manual": bool(request_id)},
    )
    try:
        ctx = JobContext(now=started, slot=slot, manual=request_id is not None)
        outcome = job.run(session, providers, ctx)
    except Exception as exc:
        session.rollback()
        log.exception("job falló", extra={"job": job.name})
        outcome = JobOutcome("error", error=f"{type(exc).__name__}: {exc}"[:2000])
    run.status = outcome.status
    run.stats = outcome.stats
    run.error = outcome.error
    run.finished_at = clock()
    session.commit()
    log.info("job terminado", extra={"job": job.name, "status": run.status, "stats": run.stats})
    release_memory()  # entre jobs el worker no necesita lo que usó este
    return run


def pending_request(session: Session) -> JobRequest | None:
    return session.scalars(
        select(JobRequest)
        .where(JobRequest.picked_at.is_(None))
        .order_by(JobRequest.requested_at, JobRequest.id)
        .limit(1)
    ).one_or_none()


def run_requests(
    session: Session, providers: Providers, jobs: Sequence[Job], clock: Clock
) -> list[JobRun]:
    """Atiende la solicitud manual más antigua: corre una vez cada job `manual`."""
    request = pending_request(session)
    if request is None:
        return []
    request.picked_at = clock()
    session.commit()
    runs = [
        run_job(session, providers, job, request.requested_at, clock, request_id=request.id)
        for job in jobs
        if job.manual
    ]
    request.done_at = clock()
    session.commit()
    return runs


def run_pending(
    session: Session, providers: Providers, jobs: Sequence[Job], clock: Clock
) -> list[JobRun]:
    """Corre las solicitudes manuales y luego una vez cada job pendiente, en serie.

    Requiere el candado (`worker_lock`).
    """
    mark_interrupted(session, clock())
    runs = run_requests(session, providers, jobs, clock)
    for job in jobs:
        slot = pending_slot(session, job, clock())
        if slot is not None:
            runs.append(run_job(session, providers, job, slot, clock))
    return runs


@contextmanager
def worker_lock(conn: Connection) -> Iterator[bool]:
    """Candado de sesión de Postgres. Devuelve `False` si otro worker lo tiene."""
    acquired = bool(conn.scalar(select(func.pg_try_advisory_lock(LOCK_KEY))))
    conn.commit()  # el candado no depende de la transacción; no la deja abierta
    try:
        yield acquired
    finally:
        if acquired:
            conn.scalar(select(func.pg_advisory_unlock(LOCK_KEY)))
            conn.commit()


def tick(
    lock_conn: Connection,
    session: Session,
    providers: Providers,
    jobs: Sequence[Job],
    clock: Clock,
) -> list[JobRun]:
    """Un ciclo del worker: toma el candado y corre lo pendiente."""
    with worker_lock(lock_conn) as acquired:
        if not acquired:
            log.debug("otro worker tiene el candado; se omite este ciclo")
            return []
        return run_pending(session, providers, jobs, clock)
