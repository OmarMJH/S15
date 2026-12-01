"""Perfil del proveedor (industria) y pares de una empresa (PLAN.md 1.10, entregable 2.5).

- **Perfil:** la industria de Finnhub mejora el sector aproximado por el SIC
  (`normalization.sectors.sector_for`). Se guarda en `company_profiles.industry`.
- **Pares:** la lista de Finnhub (misma industria). Si el usuario la edita, queda como manual y
  ya no se reemplaza; "restablecer" vuelve a la del proveedor.
- Frescura (PLAN.md 3.7): 30 días bajo demanda; el job de la lista los revisa cada 7. Si el
  proveedor falla, no se vuelve a intentar sino hasta 1 hora después.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import CompanyProfile, DataFreshness, Instrument, Peer
from app.db.upsert import upsert
from app.providers.registry import Providers
from app.providers.schemas import ProfileIn
from app.services.refresh import Outcome, run_dataset

log = logging.getLogger(__name__)

PROFILE_DATASET = "profile"
PEERS_DATASET = "peers"
ON_DEMAND_MAX_AGE = timedelta(days=30)
WATCHLIST_MAX_AGE = timedelta(days=7)
MAX_PEERS = 12
MANUAL = "manual"


def refresh_profile(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    max_age: timedelta = ON_DEMAND_MAX_AGE,
) -> Outcome:
    """Industria del proveedor al día (sin perfil del proveedor se usa el SIC)."""
    if inst.type == "etf":
        return Outcome("skipped")

    def store(profile: ProfileIn, provider: str) -> None:
        stmt = insert(CompanyProfile).values(
            instrument_id=inst.id,
            industry=profile.industry,
            website=profile.website,
            source=provider,
        )
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=[CompanyProfile.instrument_id],
                # El sitio web de la SEC manda; el del proveedor solo llena el hueco.
                set_={
                    "industry": stmt.excluded.industry,
                    "website": func.coalesce(CompanyProfile.website, stmt.excluded.website),
                },
            )
        )
        if not inst.name and profile.name:
            inst.name = profile.name

    return run_dataset(
        session,
        inst,
        PROFILE_DATASET,
        now,
        max_age,
        label="Industria",
        fetch=lambda: providers.profile.run(
            lambda p: p.get_profile(inst.symbol, instrument_id=inst.id)
        ),
        store=store,
    )


def ensure_profile(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    max_age: timedelta = ON_DEMAND_MAX_AGE,
) -> list[str]:
    """Como `refresh_profile`, pero solo devuelve los avisos (sin key no hay aviso)."""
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
    return run_dataset(
        session,
        inst,
        PEERS_DATASET,
        now,
        max_age,
        label="Pares",
        fetch=lambda: providers.peers.run(
            lambda p: p.get_peers(inst.symbol, instrument_id=inst.id)
        ),
        store=lambda symbols, provider: _replace(session, inst, symbols, provider),
    )


def ensure_peers(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    max_age: timedelta = ON_DEMAND_MAX_AGE,
) -> list[str]:
    """Avisos para la pestaña Pares: aquí sí se dice si falta la key (la pestaña quedaría vacía)."""
    outcome = refresh_peers(session, providers, inst, now, max_age)
    return [outcome.warning] if outcome.warning else []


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


def refresh_watchlist_item(
    session: Session, providers: Providers, inst: Instrument, now: datetime
) -> list[Outcome]:
    """Perfil y pares de un ticker de la lista (cada 7 días)."""
    return [
        refresh_profile(session, providers, inst, now, WATCHLIST_MAX_AGE),
        refresh_peers(session, providers, inst, now, WATCHLIST_MAX_AGE),
    ]
