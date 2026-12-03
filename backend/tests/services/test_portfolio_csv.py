"""CSV de transacciones: encabezados, fechas, números y errores por renglón."""

from datetime import date
from decimal import Decimal

import pytest

from app.services.portfolio import Draft
from app.services.portfolio_csv import MAX_ROWS, InvalidFile, parse_csv

HEADER = "fecha,tipo,ticker,cantidad,precio,comision,monto,notas\n"


def draft(text: str) -> Draft:
    (row,) = parse_csv(text)
    assert row.error is None
    assert row.draft is not None
    return row.draft


def test_formato_propio() -> None:
    rows = parse_csv(
        "﻿" + HEADER + "2024-05-01,compra,NVDA,10,900.50,1.25,,\n"
        "\n"
        '2024-06-28,Dividendo,NVDA,,,,1.00,"con coma, entre comillas"\n'
        "2024-07-01,depósito,,,,,1000,\n"
    )

    assert [r.line for r in rows] == [2, 4, 5]
    assert rows[0].draft == Draft(
        "buy", date(2024, 5, 1), "NVDA", Decimal(10), Decimal("900.50"), Decimal("1.25")
    )
    assert rows[1].draft is not None
    assert rows[1].draft.notes == "con coma, entre comillas"
    assert rows[2].draft == Draft("deposit", date(2024, 7, 1), amount=Decimal(1000))


def test_encabezados_en_ingles_con_punto_y_coma_y_negativos() -> None:
    rows = parse_csv(
        "Type;Date;Symbol;Shares;Price;Commission;Amount;Extra\n"
        "SELL;2025-01-06;brk.b;-1,250;$1,234.5;-2;;x\n"
        "withdrawal;2025-01-07;;;;;-300;x\n"
    )

    assert rows[0].draft == Draft(
        "sell", date(2025, 1, 6), "brk.b", Decimal(1250), Decimal("1234.5"), Decimal(2)
    )
    assert rows[1].draft == Draft("withdrawal", date(2025, 1, 7), amount=Decimal(300))


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("03/12/2025", "25/12/2025", date(2025, 12, 3)),  # día/mes
        ("03/12/2025", "12/25/2025", date(2025, 3, 12)),  # mes/día
    ],
)
def test_el_orden_de_la_fecha_se_deduce_del_archivo(
    first: str, second: str, expected: date
) -> None:
    rows = parse_csv(HEADER + f"{first},retiro,,,,,5,\n{second},retiro,,,,,5,\n")

    assert rows[0].draft is not None
    assert rows[0].draft.date == expected


def test_fecha_ambigua_es_un_error() -> None:
    alone = parse_csv(HEADER + "03/04/2025,retiro,,,,,5,\n")
    mixed = parse_csv(HEADER + "25/12/2025,retiro,,,,,5,\n12/25/2025,retiro,,,,,5,\n")

    assert alone[0].error == "Fecha ambigua: 03/04/2025. Usa AAAA-MM-DD"
    assert all(r.error and r.error.startswith("Fecha ambigua") for r in mixed)


@pytest.mark.parametrize(
    ("line", "error"),
    [
        ("2025-01-06,canje,AAPL,1,1,,,", "Tipo desconocido: canje"),
        ("2025-01-06,,AAPL,1,1,,,", "Tipo desconocido: (vacío)"),
        (",compra,AAPL,1,1,,,", "Falta la fecha"),
        ("2025-02-30,compra,AAPL,1,1,,,", "Fecha inválida: 2025-02-30"),
        ("ayer,compra,AAPL,1,1,,,", "Fecha inválida: ayer"),
        ('2025-01-06,compra,AAPL,"1,5",1,,,', "Número inválido en cantidad: 1,5"),
        ("2025-01-06,compra,AAPL,1,-,,,", "Número inválido en precio: -"),
        ("2025-01-06,compra,AAPL,1,1e3,,,", "Número inválido en precio: 1e3"),
    ],
)
def test_errores_por_renglon(line: str, error: str) -> None:
    (row,) = parse_csv(HEADER + line + "\n")

    assert row.draft is None
    assert row.error is not None
    assert row.error.startswith(error)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("", "vacío"),
        ("ticker,cantidad\nAAPL,1\n", "Falta la columna fecha y tipo"),
        (HEADER + "2025-01-06,retiro,,,,,5,\n" * (MAX_ROWS + 1), "más de 5000 renglones"),
    ],
)
def test_archivo_ilegible(text: str, error: str) -> None:
    with pytest.raises(InvalidFile, match=error):
        parse_csv(text)


def test_solo_encabezado() -> None:
    assert parse_csv(HEADER) == []


def test_comision_vacia_es_cero() -> None:
    assert draft(HEADER + "2025-01-06,compra,AAPL,1,1,,,\n").fees == 0
