"""Lista de interés y etiquetas (PLAN.md 1.11)."""

from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Response, status

from app.analytics.screener import magic_formula_ranks
from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.schemas import (
    TagIn,
    TagOut,
    TagPatch,
    WatchlistAdd,
    WatchlistItemOut,
    WatchlistOut,
    WatchlistPatch,
)
from app.normalization.sectors import FINANCIERO, SERVICIOS_PUBLICOS
from app.services import company_data as cd
from app.services import watchlist as wl
from app.services.snapshot import SNAPSHOT_VERSION, latest_snapshots, refresh_snapshots

router = APIRouter(tags=["lista de interés"])


def _date(value: Any) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) else None


def _item(entry: wl.Entry, snap: dict[str, Any] | None) -> WatchlistItemOut:
    inst, snap = entry.instrument, snap or {}
    return WatchlistItemOut(
        ticker=inst.symbol,
        name=inst.name,
        type="etf" if inst.type == "etf" else "stock",
        exchange=inst.exchange,
        sector=snap.get("sector"),
        industry=snap.get("industry"),
        notes=entry.item.notes,
        added_at=entry.item.added_at,
        tags=entry.tag_ids,
        as_of=_date(snap.get("as_of")),
        altman_zone=snap.get("altman_zone"),
        fundamentals_period_end=_date(snap.get("fundamentals_period_end")),
        values=snap.get("values", {}),
        flags=snap.get("flags", {}),
        na=snap.get("na", {}),
        spark=snap.get("spark", []),
    )


MAGIC_EXCLUDED = frozenset({FINANCIERO, SERVICIOS_PUBLICOS})
NA_MAGIC_SECTOR = "el Magic Formula excluye financieras y servicios públicos"


def with_rankings(snaps: dict[int, dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Agrega `magic_formula_rank`: posición dentro de la lista (es relativo, no se guarda)."""
    out = {
        iid: {**s, "values": {**s.get("values", {})}, "na": {**s.get("na", {})}}
        for iid, s in snaps.items()
    }
    candidates: dict[str, tuple[float, float]] = {}
    for iid, snap in out.items():
        values, na = snap["values"], snap["na"]
        ey, roc = values.get("earnings_yield"), values.get("return_on_capital")
        if snap.get("sector") in MAGIC_EXCLUDED:
            na["magic_formula_rank"] = NA_MAGIC_SECTOR
        elif ey is None or roc is None:
            na["magic_formula_rank"] = na.get("earnings_yield") or na.get(
                "return_on_capital", "faltan datos"
            )
        else:
            candidates[str(iid)] = (ey, roc)
    ranks = magic_formula_ranks(candidates)
    for iid, snap in out.items():
        rank = ranks.get(str(iid))
        snap["values"]["magic_formula_rank"] = float(rank) if rank is not None else None
    return out


def _ranked_snapshots(session: SessionDep, entries: list[wl.Entry]) -> dict[int, dict[str, Any]]:
    snaps = latest_snapshots(session, [e.instrument.id for e in entries])
    # Fotos de una versión anterior de la app (les faltan campos): se recalculan ya, sin
    # esperar al job; solo leen datos guardados.
    stale = [
        e.instrument
        for e in entries
        if snaps.get(e.instrument.id, {}).get("version") != SNAPSHOT_VERSION
        and e.instrument.id in snaps
    ]
    if stale:
        refresh_snapshots(session, stale)
        session.commit()
        snaps = latest_snapshots(session, [e.instrument.id for e in entries])
    return with_rankings(snaps)


def _one(session: SessionDep, entry: wl.Entry) -> WatchlistItemOut:
    """Un ticker con su snapshot; el ranking se calcula contra toda la lista."""
    snaps = _ranked_snapshots(session, wl.entries(session))
    return _item(entry, snaps.get(entry.instrument.id))


def _symbol(ticker: str) -> str:
    try:
        return cd.normalize_symbol(ticker)
    except cd.InvalidSymbol as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _tags(session: SessionDep) -> list[TagOut]:
    return [TagOut(id=t.id, name=t.name, color=t.color, count=n) for t, n in wl.tag_counts(session)]


@router.get("/watchlist", response_model=WatchlistOut, summary="Lista de interés con su snapshot")
def get_watchlist(session: SessionDep) -> WatchlistOut:
    entries = wl.entries(session)
    snaps = _ranked_snapshots(session, entries)
    return WatchlistOut(
        items=[_item(e, snaps.get(e.instrument.id)) for e in entries], tags=_tags(session)
    )


@router.post(
    "/watchlist",
    response_model=WatchlistItemOut,
    status_code=status.HTTP_201_CREATED,
    summary="Agrega un ticker (descarga sus datos si hace falta)",
    responses={200: {"description": "Ya estaba en la lista"}},
)
def add_to_watchlist(
    body: WatchlistAdd,
    response: Response,
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
) -> WatchlistItemOut:
    symbol = _symbol(body.ticker)
    try:
        entry, created = wl.add(
            session, providers, symbol, now, notes=body.notes, tag_ids=body.tags
        )
    except cd.NoData as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except wl.TagNotFound as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not created:
        response.status_code = status.HTTP_200_OK
    return _one(session, entry)


@router.patch("/watchlist/{ticker}", response_model=WatchlistItemOut, summary="Notas y etiquetas")
def update_watchlist_item(
    ticker: str, body: WatchlistPatch, session: SessionDep
) -> WatchlistItemOut:
    symbol = _symbol(ticker)
    try:
        entry = wl.update(
            session,
            symbol,
            notes=body.notes,
            set_notes="notes" in body.model_fields_set,
            tag_ids=body.tags,
        )
    except wl.NotInWatchlist as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except wl.TagNotFound as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _one(session, entry)


@router.delete(
    "/watchlist/{ticker}", status_code=status.HTTP_204_NO_CONTENT, summary="Quita un ticker"
)
def remove_from_watchlist(ticker: str, session: SessionDep) -> None:
    try:
        wl.remove(session, _symbol(ticker))
    except wl.NotInWatchlist as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# --- Etiquetas ---------------------------------------------------------------------------


@router.get("/tags", response_model=list[TagOut], summary="Etiquetas con su número de tickers")
def list_tags(session: SessionDep) -> list[TagOut]:
    return _tags(session)


@router.post(
    "/tags", response_model=TagOut, status_code=status.HTTP_201_CREATED, summary="Crea etiqueta"
)
def create_tag(body: TagIn, session: SessionDep) -> TagOut:
    try:
        tag = wl.create_tag(session, body.name, body.color)
    except wl.DuplicateTag as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return TagOut(id=tag.id, name=tag.name, color=tag.color)


@router.patch("/tags/{tag_id}", response_model=TagOut, summary="Renombra o cambia el color")
def update_tag(tag_id: int, body: TagPatch, session: SessionDep) -> TagOut:
    try:
        tag = wl.update_tag(session, tag_id, name=body.name, color=body.color)
    except wl.TagNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except wl.DuplicateTag as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    count = next((n for t, n in wl.tag_counts(session) if t.id == tag.id), 0)
    return TagOut(id=tag.id, name=tag.name, color=tag.color, count=count)


@router.delete(
    "/tags/{tag_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borra la etiqueta (y la quita de los tickers)",
)
def delete_tag(tag_id: int, session: SessionDep) -> None:
    try:
        wl.delete_tag(session, tag_id)
    except wl.TagNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
