"""Proceso worker: jobs programados con APScheduler (PLAN.md 2.3).

Los jobs reales (precios, filings, analistas…) llegan en la fase 2 (entregable 2.1).
Por ahora solo registra un latido para confirmar que el proceso está vivo.
"""

import logging
import signal
from types import FrameType

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_engine

log = logging.getLogger("app.worker")


def heartbeat() -> None:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        log.info("latido", extra={"database": "ok"})
    except Exception:
        log.exception("latido", extra={"database": "error"})


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)

    scheduler = BlockingScheduler(timezone=settings.jobs_timezone)
    scheduler.add_job(heartbeat, "interval", minutes=15, id="heartbeat")

    def _stop(signum: int, _frame: FrameType | None) -> None:
        log.info("deteniendo worker", extra={"signal": signum})
        scheduler.shutdown(wait=False)

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    log.info("worker iniciado", extra={"timezone": settings.jobs_timezone})
    heartbeat()
    scheduler.start()


if __name__ == "__main__":
    main()
