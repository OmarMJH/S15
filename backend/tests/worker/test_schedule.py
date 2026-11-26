from datetime import UTC, datetime, time

import pytest

from app.worker.schedule import TradingDays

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
