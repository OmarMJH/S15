"""Relevancia de titulares y resumen del sentimiento (PLAN.md 3.4)."""

from datetime import UTC, date, datetime

import pytest

from app.analytics.news import Matcher, Scored, by_day, company_aliases, tally, window


@pytest.mark.parametrize(
    ("name", "extra", "expected"),
    [
        ("NVIDIA CORP", [], ["NVIDIA"]),
        ("EXXON MOBIL CORP", [], ["EXXON MOBIL", "EXXON"]),
        # La primera palabra genérica no basta para identificarla.
        ("ADVANCED MICRO DEVICES INC", [], ["ADVANCED MICRO DEVICES"]),
        ("Alphabet Inc.", ["Google"], ["ALPHABET", "GOOGLE"]),
        ("Anthropic, PBC", [], ["ANTHROPIC"]),
        ("JPMORGAN CHASE & CO", [], ["JPMORGAN CHASE", "JPMORGAN"]),
        ("MCDONALD'S CORP", [], ["MCDONALDS"]),
        ("ASML HOLDING NV", [], ["ASML"]),
        (None, [], []),
    ],
)
def test_nombres_de_la_empresa(name: str | None, extra: list[str], expected: list[str]) -> None:
    assert company_aliases(name, extra) == expected


@pytest.mark.parametrize(
    ("symbol", "name", "headline", "mentions"),
    [
        ("NVDA", "NVIDIA CORP", "Nvidia’s new chips beat estimates", True),
        ("NVDA", "NVIDIA CORP", "NVIDIAs record quarter", True),
        ("NVDA", "NVIDIA CORP", "Why $NVDA could rally", True),
        ("NVDA", "NVIDIA CORP", "nvda is lowercase here", False),  # el ticker distingue
        ("NVDA", "NVIDIA CORP", "Oil giants bet on 2027", False),
        ("XOM", "EXXON MOBIL CORP", "ExxonMobil raises dividend", True),
        ("XOM", "EXXON MOBIL CORP", "Exxon to buy rival", True),
        ("KO", "COCA COLA CO", "Coca-Cola beats estimates", True),
        ("KO", "COCA COLA CO", "Ko sounds like a word", False),
        ("MCD", "MCDONALDS CORP", "McDonald's sales slip", True),
        ("BRK.B", "BERKSHIRE HATHAWAY INC", "BRK.B hits a record", True),
        ("F", "FORD MOTOR CO", "F is a letter", False),  # una letra no se busca
        ("F", "FORD MOTOR CO", "Ford recalls trucks", True),
    ],
)
def test_menciona_a_la_empresa(symbol: str, name: str, headline: str, mentions: bool) -> None:
    assert Matcher(symbol, company_aliases(name)).mentions(headline) is mentions


def _at(day: int, hour: int = 15) -> datetime:
    return datetime(2025, 3, day, hour, tzinfo=UTC)


ITEMS = [
    Scored(_at(3), "positiva", 0.9, True),
    Scored(_at(3), "negativa", -0.6, True),
    Scored(_at(2), "neutral", 0.0, True),
    Scored(_at(2), "positiva", 0.8, False),  # no la menciona: no cuenta
    Scored(_at(1), None, None, True),  # sin calificar: no cuenta
    # 4 de marzo 02:00 UTC = 3 de marzo 21:00 en Nueva York
    Scored(datetime(2025, 3, 4, 2, tzinfo=UTC), "positiva", 0.3, True),
    Scored(datetime(2025, 2, 20, 15, tzinfo=UTC), "negativa", -0.9, True),
]


def test_resumen_cuenta_solo_las_que_la_mencionan_y_estan_calificadas() -> None:
    t = tally(ITEMS[:5])

    assert (t.count, t.positive, t.neutral, t.negative) == (3, 1, 1, 1)
    assert t.average == pytest.approx((0.9 - 0.6 + 0.0) / 3)
    assert tally(ITEMS[:2]).average is None  # menos de 3 titulares


def test_ventanas_en_hora_de_nueva_york() -> None:
    week = window(ITEMS, date(2025, 3, 3), 7)

    assert week.count == 4  # 3-mar (3, uno de ellos a las 21:00 ET) y 2-mar (1)
    assert week.average == pytest.approx((0.9 - 0.6 + 0.0 + 0.3) / 4)
    month = window(ITEMS, date(2025, 3, 3), 30)
    assert month.count == 5
    assert month.negative == 2


def test_serie_por_dia_incluye_los_dias_sin_noticias() -> None:
    days = by_day(ITEMS, date(2025, 3, 3), 4)

    assert [d for d, _ in days] == [date(2025, 2, 28), *(date(2025, 3, n) for n in (1, 2, 3))]
    counts = [(t.count, t.average) for _, t in days]
    assert counts[0] == (0, None)
    assert counts[1] == (0, None)  # el titular del 1 no está calificado
    assert counts[2] == (1, 0.0)  # con un titular ya hay promedio del día
    assert counts[3][0] == 3
    assert counts[3][1] == pytest.approx((0.9 - 0.6 + 0.3) / 3)
