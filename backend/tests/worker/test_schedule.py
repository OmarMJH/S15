from datetime import UTC, date, datetime, time, timedelta

import pytest

from app.worker.schedule import Daily, Disabled, DuringSession, TradingDays, Weekly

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


# --- Cotizaciones con el mercado abierto ---------------------------------------------------

HOURLY = DuringSession(60)


def _et(day: int, hour: int, minute: int = 0) -> datetime:
    """Hora de Nueva York en marzo de 2025, antes del horario de verano (EST = UTC-5)."""
    return datetime(2025, 3, day, hour, minute, tzinfo=UTC) + timedelta(hours=5)


def test_cada_hora_en_punto_y_al_cierre() -> None:
    from app.core.market_calendar import sessions

    (tuesday,) = sessions(date(2025, 3, 4), date(2025, 3, 4))
    assert [f"{s:%H:%M}" for s in HOURLY.slots(tuesday)] == [
        "10:00",
        "11:00",
        "12:00",
        "13:00",
        "14:00",
        "15:00",
        "16:05",
    ]
    quarter = [f"{s:%H:%M}" for s in DuringSession(15).slots(tuesday)]
    assert quarter[:3] == ["09:45", "10:00", "10:15"]
    assert quarter[-2:] == ["15:45", "16:05"]
    # Cierre anticipado (viernes después de Acción de Gracias, 13:00).
    (black_friday,) = sessions(date(2025, 11, 28), date(2025, 11, 28))
    assert [f"{s:%H:%M}" for s in DuringSession(120).slots(black_friday)] == [
        "10:00",
        "12:00",
        "13:05",
    ]


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Martes 11:30 ET: el de las 11:00; justo a las 11:00, ese mismo.
        (_et(4, 11, 30), _et(4, 11)),
        (_et(4, 11), _et(4, 11)),
        # Antes de la primera del día (9:59): la del cierre del lunes.
        (_et(4, 9, 59), _et(3, 16, 5)),
        # En la noche, la del cierre del mismo día; el sábado, la del viernes.
        (_et(4, 20), _et(4, 16, 5)),
        (_et(8, 12), _et(7, 16, 5)),
    ],
)
def test_ultima_cotizacion_programada(now: datetime, expected: datetime) -> None:
    assert HOURLY.last_slot(now) == expected


def test_siguiente_cotizacion_y_descripcion() -> None:
    assert HOURLY.next_slot(_et(4, 11, 30)) == _et(4, 12)
    assert HOURLY.next_slot(_et(4, 16, 5)) == _et(5, 10)
    # Viernes en la noche: el lunes a las 10:00, ya en horario de verano (EDT = UTC-4).
    assert HOURLY.next_slot(_et(7, 18)) == datetime(2025, 3, 10, 14, 0, tzinfo=UTC)
    assert HOURLY.describe() == "cada 1 h en horario de NYSE"
    assert DuringSession(15).describe() == "cada 15 min en horario de NYSE"
    assert DuringSession(120).describe() == "cada 2 h en horario de NYSE"


def test_desactivado_nunca_queda_pendiente() -> None:
    off = Disabled("solo manual")
    assert off.last_slot(_et(4, 11)) is None
    assert off.describe() == "solo manual"
