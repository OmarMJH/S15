"""Horarios de los jobs (PLAN.md 2.3), en hora de Nueva York.

Cada horario responde a una sola pregunta: ¿cuál fue el último horario anterior a `now`? El
worker compara esa hora con la última ejecución registrada en `job_runs`. Por eso, aunque WSL
haya estado cerrado varios días, solo queda pendiente el horario más reciente y el job corre
una vez.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Protocol

from app.core.market_calendar import NEW_YORK, trading_days

# Ventana hacia atrás para encontrar el último día hábil (cubre feriados largos).
_LOOKBACK = timedelta(days=10)


class Schedule(Protocol):
    def last_slot(self, now: datetime) -> datetime | None:
        """Último horario programado igual o anterior a `now` (con zona horaria)."""
        ...

    def describe(self) -> str: ...


@dataclass(frozen=True)
class TradingDays:
    """Días hábiles de NYSE a la hora indicada (se saltan fines de semana y feriados)."""

    at: time

    def last_slot(self, now: datetime) -> datetime | None:
        today = now.astimezone(NEW_YORK).date()
        for day in reversed(trading_days(today - _LOOKBACK, today)):
            slot = datetime.combine(day, self.at, NEW_YORK)
            if slot <= now:
                return slot
        return None

    def describe(self) -> str:
        return f"días hábiles de NYSE, {self.at:%H:%M} (Nueva York)"


@dataclass(frozen=True)
class Daily:
    """Todos los días a la hora indicada."""

    at: time

    def last_slot(self, now: datetime) -> datetime | None:
        today = now.astimezone(NEW_YORK).date()
        slot = datetime.combine(today, self.at, NEW_YORK)
        return slot if slot <= now else slot - timedelta(days=1)

    def describe(self) -> str:
        return f"diario, {self.at:%H:%M} (Nueva York)"


WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


@dataclass(frozen=True)
class Weekly:
    """Una vez por semana: `weekday` (0 = lunes … 6 = domingo) a la hora indicada."""

    weekday: int
    at: time

    def last_slot(self, now: datetime) -> datetime | None:
        today = now.astimezone(NEW_YORK).date()
        day = today - timedelta(days=(today.weekday() - self.weekday) % 7)
        slot = datetime.combine(day, self.at, NEW_YORK)
        return slot if slot <= now else slot - timedelta(days=7)

    def describe(self) -> str:
        return f"cada {WEEKDAYS[self.weekday]}, {self.at:%H:%M} (Nueva York)"
