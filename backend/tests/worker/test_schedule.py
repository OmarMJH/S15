from datetime import UTC, datetime, time

import pytest

from app.worker.schedule import Daily, TradingDays, Weekly

SCHEDULE = TradingDays(time(18, 30))


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Jueves 10:00 ET: el último horario fue el miércoles a las 18:30 (EST = UTC-5).
        (datetime(2025, 3, 6, 15, 0, tzinfo=UTC), datetime(2025, 3, 5, 23, 30, tzinfo=UTC)),
        # Justo a la hora: cuenta el del mismo día; un segundo antes, el del día anterior.
        (datetime(2025, 3, 6, 23, 30, tzinfo=UTC), datetime(2025, 3, 6, 23, 30, tzinfo=UTC)),
        (
            datetime(2025, 3, 6, 23, 29, 59, tzinfo=UTC),
            datetime(2025, 3, 5, 23, 30, tzinfo=UTC),
        ),
        # Domingo del cambio a horario de verano: el viernes sigue en EST.
        (datetime(2025, 3, 9, 16, 0, tzinfo=UTC), datetime(2025, 3, 7, 23, 30, tzinfo=UTC)),
        # Martes después del feriado de MLK (lunes 20-ene): el viernes previo.
        (datetime(2025, 1, 21, 15, 0, tzinfo=UTC), datetime(2025, 1, 17, 23, 30, tzinfo=UTC)),
        # Sábado después de Viernes Santo (18-abr), ya en EDT (UTC-4): el jueves.
        (datetime(2025, 4, 19, 15, 0, tzinfo=UTC), datetime(2025, 4, 17, 22, 30, tzinfo=UTC)),
        # Lunes de verano a las 19:00 ET.
        (datetime(2025, 7, 7, 23, 0, tzinfo=UTC), datetime(2025, 7, 7, 22, 30, tzinfo=UTC)),
    ],
)
def test_ultimo_horario_en_dias_habiles(now: datetime, expected: datetime) -> None:
    assert SCHEDULE.last_slot(now) == expected


def test_descripcion() -> None:
    assert SCHEDULE.describe() == "días hábiles de NYSE, 18:30 (Nueva York)"


DAILY = Daily(time(7, 0))
SUNDAY = Weekly(6, time(3, 0))


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Martes 06:59 ET: el de ayer; a las 07:00, el de hoy (EST = UTC-5).
        (datetime(2025, 3, 4, 11, 59, tzinfo=UTC), datetime(2025, 3, 3, 12, 0, tzinfo=UTC)),
        (datetime(2025, 3, 4, 12, 0, tzinfo=UTC), datetime(2025, 3, 4, 12, 0, tzinfo=UTC)),
        # Sábado: también corre en fin de semana.
        (datetime(2025, 3, 8, 15, 0, tzinfo=UTC), datetime(2025, 3, 8, 12, 0, tzinfo=UTC)),
        # Lunes 10-mar (ya en EDT, UTC-4) a las 06:00 ET: el domingo a las 07:00 EDT.
        (datetime(2025, 3, 10, 10, 0, tzinfo=UTC), datetime(2025, 3, 9, 11, 0, tzinfo=UTC)),
    ],
)
def test_diario(now: datetime, expected: datetime) -> None:
    assert DAILY.last_slot(now) == expected


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Jueves 6-mar: el domingo 2-mar a las 03:00 EST.
        (datetime(2025, 3, 6, 15, 0, tzinfo=UTC), datetime(2025, 3, 2, 8, 0, tzinfo=UTC)),
        # Domingo 9-mar 01:30 EST, antes de la hora: el domingo anterior.
        (datetime(2025, 3, 9, 6, 30, tzinfo=UTC), datetime(2025, 3, 2, 8, 0, tzinfo=UTC)),
        # Ese mismo domingo cambia el horario: 07:30 UTC ya son las 03:30 EDT.
        (datetime(2025, 3, 9, 7, 30, tzinfo=UTC), datetime(2025, 3, 9, 7, 0, tzinfo=UTC)),
        # Domingo 16-mar 03:00 EDT (UTC-4).
        (datetime(2025, 3, 16, 7, 0, tzinfo=UTC), datetime(2025, 3, 16, 7, 0, tzinfo=UTC)),
    ],
)
def test_semanal(now: datetime, expected: datetime) -> None:
    assert SUNDAY.last_slot(now) == expected


def test_descripciones() -> None:
    assert DAILY.describe() == "diario, 07:00 (Nueva York)"
    assert SUNDAY.describe() == "cada domingo, 03:00 (Nueva York)"
