"""Proceso worker: cada minuto revisa qué jobs quedaron pendientes y los corre (PLAN.md 2.3).

El horario se calcula contra `job_runs` en la base, no en memoria. Por eso, al abrir WSL
después de varios días, cada job atrasado corre una sola vez (ver `app.worker.runner`).
"""

import logging
import signal
import threading
from datetime import UTC, datetime, timedelta
from types import FrameType

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_engine, get_sessionmaker
from app.providers.registry import get_providers
from app.worker.jobs import JOBS
from app.worker.runner import tick

log = logging.getLogger("app.worker")

TICK = timedelta(minutes=1)
HEARTBEAT = timedelta(minutes=15)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)

    stop = threading.Event()

    def _stop(signum: int, _frame: FrameType | None) -> None:
        log.info("deteniendo worker", extra={"signal": signum})
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    engine = get_engine()
    sessions = get_sessionmaker()
    providers = get_providers()
    try:  # el intervalo de las cotizaciones vive en la base
        with sessions() as session:
            schedules = {job.name: job.schedule_for(session).describe() for job in JOBS}
    except Exception:  # sin base todavía: el ciclo lo reintenta cada minuto
        schedules = {job.name: job.schedule.describe() for job in JOBS}
    log.info("worker iniciado", extra={"jobs": schedules})

    last_heartbeat: datetime | None = None
    while not stop.is_set():
        try:
            with engine.connect() as conn, sessions() as session:
                tick(conn, session, providers, JOBS, _utcnow)
            now = _utcnow()
            if last_heartbeat is None or now - last_heartbeat >= HEARTBEAT:
                log.info("latido", extra={"database": "ok"})
                last_heartbeat = now
        except Exception:
            log.exception("error en el ciclo del worker")
        stop.wait(TICK.total_seconds())
    log.info("worker detenido")


if __name__ == "__main__":
    main()
