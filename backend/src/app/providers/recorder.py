"""Bitácora de proveedores en la base: `api_calls` y `raw_responses` (PLAN.md 3.2).

Cada registro va en su propia transacción: se conserva aunque falle el procesamiento posterior,
y un error al registrar nunca interrumpe la carga de datos.
"""

import logging
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.db.models import ApiCall, RawResponse
from app.providers.base import CallRecord, RawRecord

log = logging.getLogger(__name__)


class DbRecorder:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self.session_factory = session_factory

    def api_call(self, record: CallRecord) -> None:
        try:
            with self.session_factory() as session:
                session.add(
                    ApiCall(
                        provider=record.provider,
                        endpoint=record.endpoint,
                        status=record.status,
                        latency_ms=record.latency_ms,
                        error=record.error,
                    )
                )
                session.commit()
        except Exception:
            log.exception("no se pudo registrar la llamada", extra={"provider": record.provider})

    def raw_response(self, record: RawRecord) -> None:
        try:
            with self.session_factory() as session:
                session.add(
                    RawResponse(
                        provider=record.provider,
                        endpoint=record.endpoint,
                        params=record.params,
                        instrument_id=record.instrument_id,
                        status=record.status,
                        payload=record.payload,
                    )
                )
                session.commit()
        except Exception:
            log.exception(
                "no se pudo guardar la respuesta cruda", extra={"provider": record.provider}
            )
