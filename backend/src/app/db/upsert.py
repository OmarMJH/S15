"""Upsert idempotente por llave natural (PLAN.md 3.1): repetir una carga nunca duplica."""

from collections.abc import Mapping, Sequence
from typing import Any, cast

from sqlalchemy import Table, UniqueConstraint, func, inspect
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import DeclarativeBase, Session

# Postgres admite como máximo 65 535 parámetros por sentencia.
_MAX_PARAMS = 65_535
_TIMESTAMP_COLUMNS = ("loaded_at", "updated_at")


def upsert(
    session: Session,
    model: type[DeclarativeBase],
    rows: Sequence[Mapping[str, Any]],
    *,
    constraint: str | None = None,
    update_columns: Sequence[str] | None = None,
) -> int:
    """Inserta `rows` o actualiza las existentes. Devuelve cuántas filas se enviaron.

    La llave de conflicto es la llave primaria del modelo, o `constraint` si se indica
    (para llaves naturales con columnas nulas, como `xbrl_facts`).
    Las columnas `loaded_at`/`updated_at` se renuevan en cada actualización.
    """
    if not rows:
        return 0

    table = cast(Table, model.__table__)
    mapper = inspect(model)
    pk_columns = [col.name for col in mapper.primary_key]
    keys = list(rows[0].keys())

    if update_columns is None:
        excluded_from_update = set(pk_columns) if constraint is None else {"id"}
        if constraint is not None:
            uc = next(
                c
                for c in table.constraints
                if isinstance(c, UniqueConstraint) and c.name == constraint
            )
            excluded_from_update |= {col.name for col in uc.columns}
        update_columns = [k for k in keys if k not in excluded_from_update]

    chunk_size = max(1, _MAX_PARAMS // max(1, len(keys)))
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start : start + chunk_size]
        stmt = insert(table).values(list(chunk))
        set_: dict[str, Any] = {col: stmt.excluded[col] for col in update_columns}
        for ts_col in _TIMESTAMP_COLUMNS:
            if ts_col in table.c and ts_col not in set_:
                set_[ts_col] = func.now()
        if constraint is not None:
            stmt = (
                stmt.on_conflict_do_update(constraint=constraint, set_=set_)
                if set_
                else stmt.on_conflict_do_nothing(constraint=constraint)
            )
        else:
            stmt = (
                stmt.on_conflict_do_update(index_elements=pk_columns, set_=set_)
                if set_
                else stmt.on_conflict_do_nothing(index_elements=pk_columns)
            )
        session.execute(stmt)
    return len(rows)
