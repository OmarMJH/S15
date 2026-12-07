"""Calendario de NYSE: días hábiles, horario de cada sesión y último cierre válido (PLAN.md 2.2
y 3.4)."""

from dataclasses import dataclass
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


@dataclass(frozen=True)
class MarketSession:
    """Sesión regular de NYSE: apertura y cierre con zona horaria (respeta cierres anticipados)."""

    day: date
    open: datetime
    close: datetime


def sessions(start: date, end: date) -> list[MarketSession]:
    """Sesiones de NYSE entre `start` y `end`, inclusive, en orden."""
    if end < start:
        return []
    schedule = _calendar().schedule(start_date=start.isoformat(), end_date=end.isoformat())
    return [
        MarketSession(
            day=pd.Timestamp(day).date(),
            open=pd.Timestamp(opens).tz_convert(NEW_YORK).to_pydatetime(),
            close=pd.Timestamp(closes).tz_convert(NEW_YORK).to_pydatetime(),
        )
        for day, opens, closes in zip(
            schedule.index,
            schedule["market_open"].tolist(),
            schedule["market_close"].tolist(),
            strict=True,
        )
    ]


def current_session(now: datetime) -> MarketSession:
    """Sesión en curso a la hora `now`, o la última que ya abrió (antes de abrir, la anterior)."""
    today = now.astimezone(NEW_YORK).date()
    for item in reversed(sessions(today - timedelta(days=10), today)):
        if item.open <= now:
            return item
    raise RuntimeError(f"sin sesiones de NYSE en los 10 días previos a {today:%Y-%m-%d}")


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
