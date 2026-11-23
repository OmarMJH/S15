from datetime import UTC, date, datetime

import pytest

from app.core.market_calendar import last_completed_session, trading_days
from app.providers.schemas import PriceBar
from app.services.quality import check_prices


def bar(day: date, close: float, **kw: float | int | None) -> PriceBar:
    values: dict[str, float | int | None] = {
        "open": close,
        "high": close * 1.01,
        "low": close * 0.99,
        "volume": 100,
        **kw,
    }
    return PriceBar(date=day, close=close, adj_close=close, **values)  # type: ignore[arg-type]


def test_datos_limpios_no_generan_issues() -> None:
    bars = [bar(date(2024, 1, 2), 10), bar(date(2024, 1, 3), 10.5)]
    assert check_prices(bars) == []


def test_detecta_ohlc_incoherente_precio_no_positivo_y_volumen_negativo() -> None:
    bars = [
        bar(date(2024, 1, 2), 10, high=9.0),  # high < close
        bar(date(2024, 1, 3), 10, low=0.0),
        bar(date(2024, 1, 4), 10, volume=-5),
    ]
    checks = {i.check: i.details for i in check_prices(bars)}

    assert checks["ohlc_inconsistente"]["dates"] == ["2024-01-02"]
    assert checks["precio_no_positivo"]["dates"] == ["2024-01-03"]
    assert checks["volumen_negativo"]["count"] == 1


def test_salto_mayor_al_50_por_ciento_sin_split() -> None:
    bars = [bar(date(2024, 6, 7), 100), bar(date(2024, 6, 10), 10), bar(date(2024, 6, 11), 30)]

    sin_split = {i.check: i.details for i in check_prices(bars)}
    con_split = {i.check for i in check_prices(bars, [date(2024, 6, 10), date(2024, 6, 11)])}

    assert sin_split["salto_sin_split"]["dates"] == ["2024-06-10", "2024-06-11"]
    assert "salto_sin_split" not in con_split


def test_dias_faltantes_segun_calendario() -> None:
    bars = [bar(date(2024, 7, 1), 10), bar(date(2024, 7, 2), 10), bar(date(2024, 7, 8), 10)]

    issues = {i.check: i.details for i in check_prices(bars, expected_days=trading_days)}

    # 3 y 5 de julio faltan; el 4 es feriado y no cuenta.
    assert issues["dias_faltantes"]["dates"] == ["2024-07-03", "2024-07-05"]


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2024, 7, 5, 0, 0, tzinfo=UTC), date(2024, 7, 3)),  # 4-jul feriado
        (datetime(2024, 7, 8, 14, 0, tzinfo=UTC), date(2024, 7, 5)),  # lunes antes del cierre
        (datetime(2024, 7, 8, 20, 15, tzinfo=UTC), date(2024, 7, 5)),  # 16:15 ET: sin publicar
        (datetime(2024, 7, 8, 20, 31, tzinfo=UTC), date(2024, 7, 8)),  # 16:31 ET: publicado
        (datetime(2024, 11, 29, 18, 31, tzinfo=UTC), date(2024, 11, 29)),  # cierre anticipado 13:00
    ],
)
def test_ultima_sesion_cerrada(now: datetime, expected: date) -> None:
    assert last_completed_session(now) == expected


def test_dias_habiles() -> None:
    assert len(trading_days(date(2024, 1, 1), date(2024, 12, 31))) == 252
    assert trading_days(date(2024, 1, 2), date(2024, 1, 1)) == []
