"""Screener sobre la lista de interés (PLAN.md 1.11): catálogo, presets y filtros guardados.

El navegador filtra y ordena el snapshot completo de la lista (PLAN.md 2.5); aquí solo vive la
definición de los campos, los presets y los filtros guardados.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import SessionDep
from app.api.labels import LIST_FIELD_GROUPS, LIST_FLAGS
from app.api.schemas import (
    FieldGroupOut,
    FieldOut,
    FlagFilter,
    FlagOut,
    InFilter,
    PresetOut,
    RangeFilter,
    SavedScreenIn,
    SavedScreenOut,
    ScreenDefinition,
    ScreenerMetaOut,
    ScreenSort,
)
from app.db.models import SavedScreen

router = APIRouter(tags=["lista de interés"])

FIELD_KEYS = frozenset(key for _, _, items in LIST_FIELD_GROUPS for key, _, _ in items)
FLAG_KEYS = frozenset(key for key, _ in LIST_FLAGS)
# Columnas de texto que también se pueden ordenar.
TEXT_SORTS = frozenset({"ticker", "sector"})

PRESETS: list[PresetOut] = [
    PresetOut(
        key="value",
        name="Value",
        description="P/E ≤ 15, P/B ≤ 2 y F-Score ≥ 7: barata y con fundamentales que mejoran.",
        filters=[
            RangeFilter(field="pe", max=15),
            RangeFilter(field="pb", max=2),
            RangeFilter(field="piotroski", min=7),
        ],
        columns=["price", "pe", "pb", "piotroski", "dividend_yield", "return_1y"],
        sort=ScreenSort(field="pe"),
    ),
    PresetOut(
        key="quality",
        name="Quality",
        description=(
            "ROIC > 15 %, margen operativo estable (variación de 5 años ≤ 3 puntos) y deuda "
            "neta / EBITDA < 2."
        ),
        filters=[
            RangeFilter(field="roic", min=0.15),
            RangeFilter(field="operating_margin_stability", max=0.03),
            RangeFilter(field="net_debt_to_ebitda", max=2),
        ],
        columns=[
            "roic",
            "operating_margin",
            "operating_margin_stability",
            "net_debt_to_ebitda",
            "piotroski",
            "pe",
        ],
        sort=ScreenSort(field="roic", desc=True),
    ),
    PresetOut(
        key="growth",
        name="Growth",
        description="Ingresos con CAGR de 3 años ≥ 15 %.",
        filters=[RangeFilter(field="revenue_cagr_3y", min=0.15)],
        columns=["revenue_cagr_3y", "revenue_growth", "eps_growth", "ps", "pe", "return_1y"],
        sort=ScreenSort(field="revenue_cagr_3y", desc=True),
    ),
    PresetOut(
        key="dividends",
        name="Dividendos",
        description=(
            "Dividend yield ≥ 3 %, payout ≤ 70 % y dividendo creciente (CAGR del DPS a 5 años > 0)."
        ),
        filters=[
            RangeFilter(field="dividend_yield", min=0.03),
            RangeFilter(field="payout", max=0.70),
            RangeFilter(field="dividends_per_share_cagr_5y", min=0.001),
        ],
        columns=[
            "dividend_yield",
            "payout",
            "fcf_payout",
            "dividends_per_share_cagr_5y",
            "dps_growth",
            "pe",
        ],
        sort=ScreenSort(field="dividend_yield", desc=True),
    ),
    PresetOut(
        key="magic",
        name="Magic Formula",
        description=(
            "Ranking de Greenblatt dentro de la lista: earnings yield alto y retorno sobre "
            "capital alto. Excluye financieras y servicios públicos."
        ),
        filters=[RangeFilter(field="magic_formula_rank", min=1)],
        columns=[
            "magic_formula_rank",
            "earnings_yield",
            "return_on_capital",
            "ev_ebit",
            "market_cap",
        ],
        sort=ScreenSort(field="magic_formula_rank"),
    ),
    PresetOut(
        key="momentum",
        name="Momentum",
        description="Precio sobre la SMA 200 y rendimiento positivo a 6 y 12 meses.",
        filters=[
            FlagFilter(field="above_sma200"),
            RangeFilter(field="return_6m", min=0),
            RangeFilter(field="return_1y", min=0),
        ],
        columns=["return_1m", "return_3m", "return_6m", "return_1y", "pct_from_high", "rsi_14"],
        sort=ScreenSort(field="return_1y", desc=True),
    ),
]


def definition_errors(defn: ScreenDefinition) -> list[str]:
    """Campos desconocidos en filtros, columnas u orden."""
    errors: list[str] = []
    for f in defn.filters:
        if isinstance(f, RangeFilter):
            if f.field not in FIELD_KEYS:
                errors.append(f"campo desconocido en un filtro: {f.field}")
            if f.min is not None and f.max is not None and f.min > f.max:
                errors.append(f"{f.field}: el mínimo es mayor que el máximo")
        elif isinstance(f, FlagFilter) and f.field not in FLAG_KEYS:
            errors.append(f"señal desconocida en un filtro: {f.field}")
        elif (
            isinstance(f, InFilter) and f.field == "tags" and not all(v.isdigit() for v in f.values)
        ):
            errors.append("las etiquetas se filtran por id")
    errors += [f"columna desconocida: {c}" for c in defn.columns if c not in FIELD_KEYS]
    if defn.sort and defn.sort.field not in FIELD_KEYS | TEXT_SORTS:
        errors.append(f"orden por un campo desconocido: {defn.sort.field}")
    return errors


@router.get("/screener/meta", response_model=ScreenerMetaOut, summary="Campos, señales y presets")
def screener_meta() -> ScreenerMetaOut:
    return ScreenerMetaOut(
        groups=[
            FieldGroupOut(
                key=key,
                label=label,
                fields=[FieldOut(key=k, label=lbl, format=fmt) for k, lbl, fmt in items],
            )
            for key, label, items in LIST_FIELD_GROUPS
        ],
        flags=[FlagOut(key=k, label=lbl) for k, lbl in LIST_FLAGS],
        presets=PRESETS,
    )


# --- Filtros guardados -------------------------------------------------------------------


def _out(screen: SavedScreen) -> SavedScreenOut:
    return SavedScreenOut.model_validate(
        {
            "id": screen.id,
            "name": screen.name,
            "filters": screen.filters,
            "columns": screen.columns,
            "sort": screen.sort,
            "created_at": screen.created_at,
            "updated_at": screen.updated_at,
        }
    )


def _validate(session: Session, body: SavedScreenIn, exclude: int | None = None) -> str:
    errors = definition_errors(body)
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(status_code=422, detail="El filtro necesita un nombre")
    stmt = select(SavedScreen.id).where(func.lower(SavedScreen.name) == name.lower())
    if exclude is not None:
        stmt = stmt.where(SavedScreen.id != exclude)
    if session.scalar(stmt) is not None:
        raise HTTPException(status_code=409, detail=f"Ya existe un filtro llamado «{name}»")
    return name


def _apply(screen: SavedScreen, body: SavedScreenIn, name: str) -> None:
    dumped = body.model_dump(mode="json")
    screen.name = name
    screen.filters = dumped["filters"]
    screen.columns = dumped["columns"]
    screen.sort = dumped["sort"]


@router.get("/screens", response_model=list[SavedScreenOut], summary="Filtros guardados")
def list_screens(session: SessionDep) -> list[SavedScreenOut]:
    return [_out(s) for s in session.scalars(select(SavedScreen).order_by(SavedScreen.name))]


@router.post(
    "/screens",
    response_model=SavedScreenOut,
    status_code=status.HTTP_201_CREATED,
    summary="Guarda un filtro",
)
def create_screen(body: SavedScreenIn, session: SessionDep) -> SavedScreenOut:
    name = _validate(session, body)
    screen = SavedScreen()
    _apply(screen, body, name)
    session.add(screen)
    session.commit()
    return _out(screen)


@router.put("/screens/{screen_id}", response_model=SavedScreenOut, summary="Reemplaza un filtro")
def replace_screen(screen_id: int, body: SavedScreenIn, session: SessionDep) -> SavedScreenOut:
    screen = session.get(SavedScreen, screen_id)
    if screen is None:
        raise HTTPException(status_code=404, detail=f"No existe el filtro {screen_id}")
    name = _validate(session, body, exclude=screen_id)
    _apply(screen, body, name)
    screen.updated_at = datetime.now(UTC)
    session.commit()
    return _out(screen)


@router.delete(
    "/screens/{screen_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Borra un filtro"
)
def delete_screen(screen_id: int, session: SessionDep) -> None:
    screen = session.get(SavedScreen, screen_id)
    if screen is None:
        raise HTTPException(status_code=404, detail=f"No existe el filtro {screen_id}")
    session.delete(screen)
    session.commit()
