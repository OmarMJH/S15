"""Reloj y fechas comunes de las pruebas del worker."""

from datetime import UTC, datetime, timedelta

# Viernes 28-feb-2025 a las 18:30 ET (EST = UTC-5): horario del job antes de "cerrar WSL".
FRIDAY_SLOT = datetime(2025, 2, 28, 23, 30, tzinfo=UTC)
# Jueves 6-mar-2025 10:00 ET: se perdieron los horarios de lunes, martes y miércoles.
THURSDAY = datetime(2025, 3, 6, 15, 0, tzinfo=UTC)
WEDNESDAY_SLOT = datetime(2025, 3, 5, 23, 30, tzinfo=UTC)
THURSDAY_SLOT = datetime(2025, 3, 6, 23, 30, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)
