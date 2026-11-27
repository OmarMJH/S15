"""Catálogo de campos de la lista de interés y el screener (PLAN.md 1.11)."""

from fastapi import APIRouter

from app.api.labels import LIST_FIELD_GROUPS, LIST_FLAGS
from app.api.schemas import FieldGroupOut, FieldOut, FlagOut, ScreenerMetaOut

router = APIRouter(prefix="/screener", tags=["lista de interés"])


@router.get("/meta", response_model=ScreenerMetaOut, summary="Campos, señales y presets")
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
    )
