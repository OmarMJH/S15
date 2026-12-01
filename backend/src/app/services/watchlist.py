"""Lista de interés y etiquetas (PLAN.md 1.11 y 3.2).

La lista es el universo del screener y de la actualización diaria del worker. Al agregar un
ticker se descargan sus datos en ese momento (igual que al abrir la ficha) y se guarda su
snapshot, para que aparezca completo en la lista sin esperar al job.
"""

from collections import defaultdict
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import Instrument, Tag, WatchlistItem, WatchlistItemTag
from app.providers.registry import Providers
from app.services import company_data as cd
from app.services.peers import ensure_profile
from app.services.snapshot import refresh_snapshots

PALETTE_SIZE = 6
MAX_TAG_LENGTH = 32


class NotInWatchlist(LookupError):
    pass


class TagNotFound(LookupError):
    pass


class DuplicateTag(ValueError):
    pass


@dataclass(frozen=True)
class Entry:
    instrument: Instrument
    item: WatchlistItem
    tag_ids: list[int]


def watchlist_instruments(session: Session) -> list[Instrument]:
    """Instrumentos de la lista, en orden alfabético."""
    return list(
        session.scalars(
            select(Instrument)
            .join(WatchlistItem, WatchlistItem.instrument_id == Instrument.id)
            .order_by(Instrument.symbol)
        )
    )


def entries(session: Session) -> list[Entry]:
    rows = session.execute(
        select(Instrument, WatchlistItem)
        .join(WatchlistItem, WatchlistItem.instrument_id == Instrument.id)
        .order_by(Instrument.symbol)
    ).all()
    tags: dict[int, list[int]] = defaultdict(list)
    for iid, tag_id in session.execute(
        select(WatchlistItemTag.instrument_id, WatchlistItemTag.tag_id).order_by(
            WatchlistItemTag.tag_id
        )
    ):
        tags[iid].append(tag_id)
    return [Entry(inst, item, tags[inst.id]) for inst, item in rows]


def get_entry(session: Session, symbol: str) -> Entry:
    found = next((e for e in entries(session) if e.instrument.symbol == symbol), None)
    if found is None:
        raise NotInWatchlist(f"{symbol} no está en la lista de interés")
    return found


def _check_tags(session: Session, tag_ids: Sequence[int]) -> None:
    known = set(session.scalars(select(Tag.id).where(Tag.id.in_(tag_ids))))
    missing = sorted(set(tag_ids) - known)
    if missing:
        raise TagNotFound(f"Etiquetas inexistentes: {', '.join(map(str, missing))}")


def _set_tags(session: Session, instrument_id: int, tag_ids: Sequence[int]) -> None:
    _check_tags(session, tag_ids)
    session.execute(delete(WatchlistItemTag).where(WatchlistItemTag.instrument_id == instrument_id))
    session.add_all(
        WatchlistItemTag(instrument_id=instrument_id, tag_id=t) for t in sorted(set(tag_ids))
    )


def add(
    session: Session,
    providers: Providers,
    symbol: str,
    now: datetime,
    *,
    notes: str | None = None,
    tag_ids: Sequence[int] = (),
) -> tuple[Entry, bool]:
    """Agrega el ticker (o devuelve el que ya estaba). `True` si se agregó ahora.

    Lanza `cd.NoData` si no hay precios: un ticker sin precios no puede estar en la lista.
    """
    inst = cd.ensure_instrument(session, providers, symbol, now)
    existing = session.get(WatchlistItem, inst.id)
    if existing is not None:
        return get_entry(session, inst.symbol), False
    _check_tags(session, tag_ids)
    cd.ensure_prices(session, providers, inst, now)  # NoData si no hay ningún precio
    cd.ensure_fundamentals(session, providers, inst, now)
    ensure_profile(session, providers, inst, now)  # industria → sector del snapshot
    bench = cd.ensure_instrument(session, providers, cd.BENCHMARK, now)
    with suppress(cd.NoData):  # sin benchmark, beta queda N/A en el snapshot
        cd.ensure_prices(session, providers, bench, now)
    session.add(WatchlistItem(instrument_id=inst.id, notes=(notes or "").strip() or None))
    session.flush()
    _set_tags(session, inst.id, tag_ids)
    refresh_snapshots(session, [inst])
    session.commit()
    return get_entry(session, inst.symbol), True


def update(
    session: Session,
    symbol: str,
    *,
    notes: str | None = None,
    set_notes: bool = False,
    tag_ids: Sequence[int] | None = None,
) -> Entry:
    entry = get_entry(session, symbol)
    if set_notes:
        entry.item.notes = (notes or "").strip() or None
    if tag_ids is not None:
        _set_tags(session, entry.instrument.id, tag_ids)
    session.commit()
    return get_entry(session, symbol)


def remove(session: Session, symbol: str) -> None:
    entry = get_entry(session, symbol)
    session.delete(entry.item)
    session.commit()


# --- Etiquetas ---------------------------------------------------------------------------


def tag_counts(session: Session) -> list[tuple[Tag, int]]:
    counts = dict(
        session.execute(
            select(WatchlistItemTag.tag_id, func.count()).group_by(WatchlistItemTag.tag_id)
        ).all()
    )
    return [(t, int(counts.get(t.id, 0))) for t in session.scalars(select(Tag).order_by(Tag.name))]


def _clean_name(name: str) -> str:
    clean = " ".join(name.split())
    if not clean:
        raise ValueError("La etiqueta necesita un nombre")
    if len(clean) > MAX_TAG_LENGTH:
        raise ValueError(f"Máximo {MAX_TAG_LENGTH} caracteres")
    return clean


def _ensure_unique(session: Session, name: str, exclude: int | None = None) -> None:
    stmt = select(Tag.id).where(func.lower(Tag.name) == name.lower())
    if exclude is not None:
        stmt = stmt.where(Tag.id != exclude)
    if session.scalar(stmt) is not None:
        raise DuplicateTag(f"Ya existe la etiqueta «{name}»")


def next_color(session: Session) -> int:
    """Primer color de la paleta que no usa ninguna etiqueta; si ya están todos, el menos usado."""
    used: dict[int, int] = defaultdict(int)
    for color, count in session.execute(select(Tag.color, func.count()).group_by(Tag.color)):
        used[color] = count
    return min(range(1, PALETTE_SIZE + 1), key=lambda c: (used[c], c))


def create_tag(session: Session, name: str, color: int | None = None) -> Tag:
    clean = _clean_name(name)
    _ensure_unique(session, clean)
    tag = Tag(name=clean, color=color or next_color(session))
    session.add(tag)
    session.commit()
    return tag


def update_tag(session: Session, tag_id: int, *, name: str | None, color: int | None) -> Tag:
    tag = session.get(Tag, tag_id)
    if tag is None:
        raise TagNotFound(f"No existe la etiqueta {tag_id}")
    if name is not None:
        clean = _clean_name(name)
        _ensure_unique(session, clean, exclude=tag_id)
        tag.name = clean
    if color is not None:
        tag.color = color
    session.commit()
    return tag


def delete_tag(session: Session, tag_id: int) -> None:
    tag = session.get(Tag, tag_id)
    if tag is None:
        raise TagNotFound(f"No existe la etiqueta {tag_id}")
    session.delete(tag)
    session.commit()
