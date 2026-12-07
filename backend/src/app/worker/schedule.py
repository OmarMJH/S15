"""Horarios de los jobs (PLAN.md 2.3), en hora de Nueva York.

Cada horario responde a una sola pregunta: ¿cuál fue el último horario anterior a `now`? El
worker compara esa hora con la última ejecución registrada en `job_runs`. Por eso, aunque WSL
haya estado cerrado varios días, solo queda pendiente el horario más reciente y el job corre
una vez.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Protocol

from app.core.market_calendar import NEW_YORK, MarketSession, sessions, trading_days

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


# Después del cierre, una última cotización: la subasta de cierre tarda unos minutos en salir.
CLOSE_DELAY = timedelta(minutes=5)


def describe_minutes(minutes: int) -> str:
    if minutes % 60 == 0:
        return "1 h" if minutes == 60 else f"{minutes // 60} h"
    return f"{minutes} min"


@dataclass(frozen=True)
class DuringSession:
    """Cada `minutes` minutos durante la sesión regular de NYSE, más uno al cierre.

    Los horarios caen en múltiplos del intervalo contados desde la medianoche de Nueva York
    (cada hora: 10:00, 11:00 … 15:00; cada 15 min: 9:45, 10:00 …), después de la apertura y
    antes del cierre, más el cierre + 5 min. Respeta feriados y cierres anticipados.
    """

    minutes: int

    def slots(self, session: MarketSession) -> list[datetime]:
        step = timedelta(minutes=self.minutes)
        midnight = datetime.combine(session.day, time(), NEW_YORK)
        slot = midnight + ((session.open - midnight) // step + 1) * step
        out = []
        while slot < session.close:
            out.append(slot)
            slot += step
        out.append(session.close + CLOSE_DELAY)
        return out

    def last_slot(self, now: datetime) -> datetime | None:
        today = now.astimezone(NEW_YORK).date()
        for session in reversed(sessions(today - _LOOKBACK, today)):
            past = [slot for slot in self.slots(session) if slot <= now]
            if past:
                return past[-1]
        return None

    def next_slot(self, now: datetime) -> datetime | None:
        """Primer horario posterior a `now` (para mostrar cuándo llega la siguiente)."""
        today = now.astimezone(NEW_YORK).date()
        for session in sessions(today, today + _LOOKBACK):
            upcoming = [slot for slot in self.slots(session) if slot > now]
            if upcoming:
                return upcoming[0]
        return None

    def describe(self) -> str:
        return f"cada {describe_minutes(self.minutes)} en horario de NYSE"


@dataclass(frozen=True)
class Disabled:
    """Sin horario: el job solo corre con «Actualizar ahora»."""

    reason: str

    def last_slot(self, now: datetime) -> datetime | None:
        return None

    def describe(self) -> str:
        return self.reason
