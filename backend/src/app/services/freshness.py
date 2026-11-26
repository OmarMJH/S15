"""Registro de frescura por instrumento y dataset (`data_freshness`, PLAN.md 2.11)."""

from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import DataFreshness, DataIssue
from app.db.upsert import upsert
from app.services.quality import Issue

_KEY = "uq_data_freshness_natural_key"


def _now() -> datetime:
    return datetime.now(UTC)


def mark_success(session: Session, instrument_id: int | None, dataset: str, source: str) -> None:
    now = _now()
    upsert(
        session,
        DataFreshness,
        [
            {
                "instrument_id": instrument_id,
                "dataset": dataset,
                "last_success_at": now,
                "last_attempt_at": now,
                "last_error": None,
                "source": source,
            }
        ],
        constraint=_KEY,
    )


def mark_failure(session: Session, instrument_id: int | None, dataset: str, error: str) -> None:
    """Registra el intento fallido sin borrar la fecha del último éxito."""
    upsert(
        session,
        DataFreshness,
        [
            {
                "instrument_id": instrument_id,
                "dataset": dataset,
                "last_attempt_at": _now(),
                "last_error": error[:2000],
            }
        ],
        constraint=_KEY,
    )


def get_freshness(
    session: Session, instrument_id: int | None, dataset: str
) -> DataFreshness | None:
    stmt = select(DataFreshness).where(DataFreshness.dataset == dataset)
    stmt = stmt.where(
        DataFreshness.instrument_id.is_(None)
        if instrument_id is None
        else DataFreshness.instrument_id == instrument_id
    )
    return session.scalars(stmt).one_or_none()


def resolve_issues(session: Session, instrument_id: int | None, dataset: str) -> None:
    """Marca como resueltos los avisos abiertos de un dataset que se recalcula completo."""
    session.execute(
        update(DataIssue)
        .where(
            DataIssue.instrument_id == instrument_id,
            DataIssue.dataset == dataset,
            DataIssue.resolved.is_(False),
        )
        .values(resolved=True)
    )


def record_issues(
    session: Session, instrument_id: int | None, dataset: str, issues: Iterable[Issue]
) -> int:
    rows = [
        DataIssue(instrument_id=instrument_id, dataset=dataset, check=i.check, details=i.details)
        for i in issues
    ]
    session.add_all(rows)
    return len(rows)
