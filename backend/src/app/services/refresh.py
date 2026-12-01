"""Refresco de un dataset por instrumento con su política de frescura (PLAN.md 3.7).

Lo usan el perfil, los pares, los analistas, los eventos, los insiders, la propiedad y las
noticias:

- Si la última carga exitosa tiene menos de `max_age`, no se pide nada.
- Si falló hace menos de 1 hora, tampoco: no se insiste en cada petición.
- "Sin datos" del proveedor (un ETF, un emisor 20-F) cuenta como carga exitosa.
- Sin key (o sin proveedor) es `not_configured`: los datos son opcionales y la ficha no se
  llena de avisos.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy.orm import Session

from app.db.models import Instrument
from app.providers.base import AllProvidersFailed, ChainResult, EmptyData, NotConfigured
from app.services import freshness

RETRY_AFTER = timedelta(hours=1)

Status = Literal["skipped", "updated", "not_configured", "failed"]


@dataclass(frozen=True)
class Outcome:
    """Resultado de revisar un dataset: `skipped` si estaba al día (o no aplica)."""

    status: Status
    warning: str | None = None

    @property
    def warnings(self) -> list[str]:
        return [self.warning] if self.warning and self.status == "failed" else []


def describe(exc: AllProvidersFailed) -> str:
    for err in exc.errors:
        if isinstance(err, NotConfigured):
            return err.message
    return exc.errors[0].message if exc.errors else "sin proveedores configurados"


def only_empty(exc: AllProvidersFailed) -> bool:
    return bool(exc.errors) and all(isinstance(e, EmptyData) for e in exc.errors)


def not_configured(exc: AllProvidersFailed) -> bool:
    return all(isinstance(e, NotConfigured) for e in exc.errors)


def due(
    session: Session, inst: Instrument, dataset: str, now: datetime, max_age: timedelta
) -> bool:
    fresh = freshness.get_freshness(session, inst.id, dataset)
    if fresh is None:
        return True
    if fresh.last_success_at is not None and now - fresh.last_success_at < max_age:
        return False
    failed_recently = (
        fresh.last_error is not None
        and fresh.last_attempt_at is not None
        and now - fresh.last_attempt_at < RETRY_AFTER
    )
    return not failed_recently


def run_dataset[T](
    session: Session,
    inst: Instrument,
    dataset: str,
    now: datetime,
    max_age: timedelta,
    *,
    label: str,
    fetch: Callable[[], ChainResult[T]],
    store: Callable[[T, str], None],
) -> Outcome:
    """Descarga y guarda el dataset si toca. `store(valor, proveedor)` escribe las filas."""
    if not due(session, inst, dataset, now, max_age):
        return Outcome("skipped")
    try:
        result = fetch()
    except AllProvidersFailed as exc:
        if only_empty(exc):
            freshness.mark_success(session, inst.id, dataset, exc.errors[0].provider)
            session.commit()
            return Outcome("updated")
        freshness.mark_failure(session, inst.id, dataset, str(exc))
        session.commit()
        status: Status = "not_configured" if not_configured(exc) else "failed"
        return Outcome(status, f"{label} sin actualizar: {describe(exc)}")
    store(result.value, result.provider)
    freshness.mark_success(session, inst.id, dataset, result.provider)
    session.commit()
    return Outcome("updated")


def classify(outcomes: list[Outcome]) -> Status:
    """Estado de un ticker en un job: el peor de sus datasets."""
    statuses = {o.status for o in outcomes}
    order: tuple[Status, ...] = ("failed", "not_configured", "updated")
    return next((s for s in order if s in statuses), "skipped")
