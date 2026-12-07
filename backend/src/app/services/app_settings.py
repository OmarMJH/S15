"""Preferencias de la app que se cambian desde la interfaz y lee el worker (`app_settings`).

Por ahora una sola: cada cuánto se piden las cotizaciones de la lista en horario de mercado.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.db.models import AppSetting
from app.db.upsert import upsert

QUOTE_INTERVAL = "quote_interval_minutes"
# Minutos entre cotizaciones con el mercado abierto; 0 = solo el cierre diario.
QUOTE_INTERVALS = (15, 30, 60, 120, 0)
DEFAULT_QUOTE_INTERVAL = 60


class InvalidSetting(ValueError):
    pass


def _get(session: Session, key: str, default: Any) -> Any:
    row = session.get(AppSetting, key)
    return default if row is None else row.value


def _set(session: Session, key: str, value: Any) -> None:
    upsert(session, AppSetting, [{"key": key, "value": value}])


def quote_interval(session: Session) -> int:
    """Intervalo guardado; si no hay (o quedó uno que ya no se ofrece), el de por omisión."""
    value = _get(session, QUOTE_INTERVAL, DEFAULT_QUOTE_INTERVAL)
    return value if isinstance(value, int) and value in QUOTE_INTERVALS else DEFAULT_QUOTE_INTERVAL


def set_quote_interval(session: Session, minutes: int) -> int:
    if minutes not in QUOTE_INTERVALS:
        options = ", ".join(map(str, QUOTE_INTERVALS))
        raise InvalidSetting(f"Intervalo no válido: {minutes} (opciones: {options})")
    _set(session, QUOTE_INTERVAL, minutes)
    session.commit()
    return minutes
