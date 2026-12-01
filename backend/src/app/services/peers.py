"""Perfil del proveedor (industria) y pares de una empresa (PLAN.md 1.10, entregable 2.5).

- **Perfil:** la industria de Finnhub mejora el sector aproximado por el SIC
  (`normalization.sectors.sector_for`). Se guarda en `company_profiles.industry`.
- **Pares:** la lista de Finnhub (misma industria). Si el usuario la edita, queda como manual y
  ya no se reemplaza; "restablecer" vuelve a la del proveedor.
- Frescura (PLAN.md 3.7): 30 días bajo demanda; el job de la lista los revisa cada 7. Si el
  proveedor falla, no se vuelve a intentar sino hasta 1 hora después.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import CompanyProfile, DataFreshness, Instrument, Peer
from app.db.upsert import upsert
from app.providers.base import AllProvidersFailed, EmptyData, NotConfigured
from app.providers.registry import Providers
from app.services import freshness

log = logging.getLogger(__name__)

PROFILE_DATASET = "profile"
PEERS_DATASET = "peers"
ON_DEMAND_MAX_AGE = timedelta(days=30)
WATCHLIST_MAX_AGE = timedelta(days=7)
RETRY_AFTER = timedelta(hours=1)
MAX_PEERS = 12
MANUAL = "manual"


def _describe(exc: AllProvidersFailed) -> str:
    for err in exc.errors:
        if isinstance(err, NotConfigured):
            return err.message
    return exc.errors[0].message if exc.errors else "sin proveedores configurados"


def _only_empty(exc: AllProvidersFailed) -> bool:
    return bool(exc.errors) and all(isinstance(e, EmptyData) for e in exc.errors)


def _not_configured(exc: AllProvidersFailed) -> bool:
    """Sin proveedor o sin key: es opcional, no amerita aviso en cada ficha."""
    return all(isinstance(e, NotConfigured) for e in exc.errors)


def _due(
    session: Session, inst: Instrument, dataset: str, now: datetime, max_age: timedelta
) -> bool:
    fresh = freshness.get_freshness(session, inst.id, dataset)
    if fresh is None:
        return True
    if fresh.last_success_at is not None and now - fresh.last_success_at < max_age:
        return False
    # Falló hace poco: no se insiste en cada petición.
    failed_recently = (
        fresh.last_error is not None
        and fresh.last_attempt_at is not None
        and now - fresh.last_attempt_at < RETRY_AFTER
    )
    return not failed_recently


@dataclass(frozen=True)
class Outcome:
    """Resultado de revisar un dataset: `skipped` si estaba al día (o no aplica)."""

    status: Literal["skipped", "updated", "not_configured", "failed"]
    warning: str | None = None

    @property
    def warnings(self) -> list[str]:
        return [self.warning] if self.warning else []


def refresh_profile(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    max_age: timedelta = ON_DEMAND_MAX_AGE,
) -> Outcome:
    """Industria del proveedor al día."""
    if inst.type == "etf" or not _due(session, inst, PROFILE_DATASET, now, max_age):
        return Outcome("skipped")
    try:
        result = providers.profile.run(lambda p: p.get_profile(inst.symbol, instrument_id=inst.id))
    except AllProvidersFailed as exc:
        if _only_empty(exc):  # el proveedor no lo conoce: se usa el SIC
            freshness.mark_success(session, inst.id, PROFILE_DATASET, exc.errors[0].provider)
            session.commit()
            return Outcome("updated")
        freshness.mark_failure(session, inst.id, PROFILE_DATASET, str(exc))
        session.commit()
        if _not_configured(exc):  # opcional: sin aviso en cada ficha
            return Outcome("not_configured")
        return Outcome("failed", f"Industria sin actualizar: {_describe(exc)}")
    profile = result.value
    stmt = insert(CompanyProfile).values(
        instrument_id=inst.id,
        industry=profile.industry,
        website=profile.website,
        source=result.provider,
    )
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=[CompanyProfile.instrument_id],
            set_={"industry": stmt.excluded.industry},
        )
    )
    if not inst.name and profile.name:
        inst.name = profile.name
    freshness.mark_success(session, inst.id, PROFILE_DATASET, result.provider)
    session.commit()
    return Outcome("updated")


def ensure_profile(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    max_age: timedelta = ON_DEMAND_MAX_AGE,
) -> list[str]:
    """Como `refresh_profile`, pero solo devuelve los avisos (para la API)."""
    return refresh_profile(session, providers, inst, now, max_age).warnings


def is_manual(session: Session, inst: Instrument) -> bool:
    return bool(
        session.scalar(select(exists().where(Peer.instrument_id == inst.id, Peer.source == MANUAL)))
    )


def peer_symbols(session: Session, inst: Instrument) -> list[str]:
    return list(
        session.scalars(
            select(Peer.peer_symbol).where(Peer.instrument_id == inst.id).order_by(Peer.position)
        )
    )


def _replace(session: Session, inst: Instrument, symbols: list[str], source: str) -> None:
    session.execute(delete(Peer).where(Peer.instrument_id == inst.id))
    upsert(
        session,
        Peer,
        [
            {"instrument_id": inst.id, "peer_symbol": s, "position": i, "source": source}
            for i, s in enumerate(symbols[:MAX_PEERS])
        ],
    )


def refresh_peers(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    max_age: timedelta = ON_DEMAND_MAX_AGE,
) -> Outcome:
    """Pares del proveedor al día, salvo que el usuario los haya editado."""
    if inst.type == "etf" or is_manual(session, inst):
        return Outcome("skipped")
    if not _due(session, inst, PEERS_DATASET, now, max_age):
        return Outcome("skipped")
    try:
        result = providers.peers.run(lambda p: p.get_peers(inst.symbol, instrument_id=inst.id))
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, inst.id, PEERS_DATASET, str(exc))
        session.commit()
        status: Literal["not_configured", "failed"] = (
            "not_configured" if _not_configured(exc) else "failed"
        )
        return Outcome(status, f"Pares sin actualizar: {_describe(exc)}")
    _replace(session, inst, result.value, result.provider)
    freshness.mark_success(session, inst.id, PEERS_DATASET, result.provider)
    session.commit()
    return Outcome("updated")


def ensure_peers(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    max_age: timedelta = ON_DEMAND_MAX_AGE,
) -> list[str]:
    """Como `refresh_peers`, pero solo devuelve los avisos (para la API)."""
    return refresh_peers(session, providers, inst, now, max_age).warnings


def set_manual_peers(session: Session, inst: Instrument, symbols: list[str]) -> list[str]:
    """Guarda la lista del usuario (sin repetidos ni el propio ticker)."""
    clean: list[str] = []
    for symbol in symbols:
        if symbol != inst.symbol and symbol not in clean:
            clean.append(symbol)
    _replace(session, inst, clean, MANUAL)
    session.commit()
    return clean[:MAX_PEERS]


def reset_peers(session: Session, inst: Instrument) -> None:
    """Vuelve a la lista del proveedor: la próxima consulta la descarga de nuevo."""
    session.execute(delete(Peer).where(Peer.instrument_id == inst.id))
    session.execute(
        delete(DataFreshness).where(
            DataFreshness.instrument_id == inst.id, DataFreshness.dataset == PEERS_DATASET
        )
    )
    session.commit()


def refresh_watchlist(
    session: Session, providers: Providers, instruments: list[Instrument], now: datetime
) -> tuple[dict[str, int], list[str], list[Instrument]]:
    """Perfil y pares de la lista cada 7 días. Devuelve conteos, errores y los que cambiaron."""
    stats = {"fresh": 0, "updated": 0, "failed": 0, "not_configured": 0}
    errors: list[str] = []
    changed: list[Instrument] = []
    for inst in instruments:
        if inst.type == "etf":
            continue
        outcomes = [
            refresh_profile(session, providers, inst, now, WATCHLIST_MAX_AGE),
            refresh_peers(session, providers, inst, now, WATCHLIST_MAX_AGE),
        ]
        statuses = {o.status for o in outcomes}
        if "failed" in statuses:
            stats["failed"] += 1
            errors.append(f"{inst.symbol}: {next(o.warning for o in outcomes if o.warning)}")
        elif "not_configured" in statuses:
            stats["not_configured"] += 1
        elif "updated" in statuses:
            stats["updated"] += 1
            changed.append(inst)
        else:
            stats["fresh"] += 1
    return stats, errors, changed
