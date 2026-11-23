"""Calendario de NYSE: días hábiles y último cierre válido (PLAN.md 2.2 y 3.4)."""

from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

NEW_YORK = ZoneInfo("America/New_York")
# Margen tras el cierre para que el proveedor publique el dato del día.
PUBLISH_DELAY = timedelta(minutes=30)


@lru_cache
def _calendar() -> Any:
    import pandas_market_calendars as mcal  # importación diferida: carga lenta

    return mcal.get_calendar("NYSE")


def trading_days(start: date, end: date) -> list[date]:
    """Sesiones de NYSE entre `start` y `end`, inclusive."""
    if end < start:
        return []
    days = _calendar().valid_days(start_date=start.isoformat(), end_date=end.isoformat())
    return [ts.date() for ts in pd.DatetimeIndex(days)]


def last_completed_session(now: datetime) -> date:
    """Fecha de la última sesión cerrada (y publicada) a la hora `now`.

    Respeta feriados y cierres anticipados. `now` debe traer zona horaria.
    """
    now_ny = now.astimezone(NEW_YORK)
    schedule = _calendar().schedule(
        start_date=(now_ny.date() - timedelta(days=10)).isoformat(),
        end_date=now_ny.date().isoformat(),
    )
    for session_day, close in zip(
        reversed(schedule.index), reversed(schedule["market_close"].tolist()), strict=True
    ):
        close_dt = pd.Timestamp(close).to_pydatetime()
        if now_ny >= close_dt + PUBLISH_DELAY:
            return pd.Timestamp(session_day).date()
    raise RuntimeError(f"sin sesiones de NYSE en los 10 días previos a {now_ny:%Y-%m-%d}")
