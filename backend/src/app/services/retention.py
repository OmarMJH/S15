"""Limpieza de datos vencidos (PLAN.md 3.2, "Retención y tamaño").

- `raw_responses`: la última respuesta de cada proveedor + endpoint + instrumento + parámetros,
  más todo lo de los últimos 30 días. "La última" es el último lote: lo descargado en la misma
  hora que la más reciente. Así se conservan juntas las respuestas de `companyfacts` de una
  empresa y de sus CIKs anteriores (la SEC no lleva el CIK en los parámetros sino en la URL), y
  `renormalize` siempre tiene con qué reprocesar. El parámetro `start` (carga incremental) no
  distingue grupos.
- `api_calls`: 90 días. `metrics_snapshot`: 1 año. Solicitudes manuales terminadas: 90 días.
- `news`: 90 días desde su publicación.
- `intraday_quotes`: 7 días (la del día deja de usarse en cuanto llega el cierre).
- `intraday_bars`: 14 días (la vista Semana usa las últimas 5 sesiones).
"""

from datetime import datetime, timedelta
from typing import cast

from sqlalchemy import CursorResult, delete, text
from sqlalchemy.orm import Session

from app.db.models import ApiCall, IntradayBar, IntradayQuote, JobRequest, MetricsSnapshot, News

RAW_RETENTION = timedelta(days=30)
RAW_BATCH = timedelta(hours=1)
API_CALLS_RETENTION = timedelta(days=90)
SNAPSHOT_RETENTION = timedelta(days=365)
REQUESTS_RETENTION = timedelta(days=90)
NEWS_RETENTION = timedelta(days=90)
QUOTES_RETENTION = timedelta(days=7)
BARS_RETENTION = timedelta(days=14)

_DELETE_RAW = text(
    """
    DELETE FROM raw_responses r
    WHERE r.fetched_at < :cutoff
      AND r.fetched_at < (
        SELECT max(n.fetched_at) - make_interval(secs => :batch)
        FROM raw_responses n
        WHERE n.provider = r.provider
          AND n.endpoint = r.endpoint
          AND n.instrument_id IS NOT DISTINCT FROM r.instrument_id
          AND (n.params - 'start') = (r.params - 'start')
      )
    """
)


def _count(result: object) -> int:
    return int(cast(CursorResult[object], result).rowcount)


def cleanup(session: Session, now: datetime) -> dict[str, int]:
    """Borra lo vencido y devuelve cuántas filas se borraron por tabla."""
    stats = {
        "raw_responses": _count(
            session.execute(
                _DELETE_RAW,
                {"cutoff": now - RAW_RETENTION, "batch": RAW_BATCH.total_seconds()},
            )
        ),
        "api_calls": _count(
            session.execute(delete(ApiCall).where(ApiCall.ts < now - API_CALLS_RETENTION))
        ),
        "metrics_snapshot": _count(
            session.execute(
                delete(MetricsSnapshot).where(
                    MetricsSnapshot.as_of < (now - SNAPSHOT_RETENTION).date()
                )
            )
        ),
        "job_requests": _count(
            session.execute(
                delete(JobRequest).where(
                    JobRequest.done_at.is_not(None),
                    JobRequest.done_at < now - REQUESTS_RETENTION,
                )
            )
        ),
        "news": _count(
            session.execute(delete(News).where(News.published_at < now - NEWS_RETENTION))
        ),
        "intraday_quotes": _count(
            session.execute(
                delete(IntradayQuote).where(
                    IntradayQuote.session_date < (now - QUOTES_RETENTION).date()
                )
            )
        ),
        "intraday_bars": _count(
            session.execute(delete(IntradayBar).where(IntradayBar.ts < now - BARS_RETENTION))
        ),
    }
    session.commit()
    return stats
