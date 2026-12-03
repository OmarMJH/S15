"""Lectura del CSV de transacciones del portafolio (PLAN.md 1.15).

Columnas: `fecha`, `tipo`, `ticker`, `cantidad`, `precio`, `comision`, `monto`, `notas` (también
con su nombre en inglés, en cualquier orden y con mayúsculas o acentos). Es el mismo formato que
exporta la app.

- **Separador:** coma, punto y coma o tabulador, según el encabezado.
- **Fechas:** `AAAA-MM-DD`. Excel las reescribe como `03/12/2026` al guardar; el orden (día/mes o
  mes/día) se deduce de todo el archivo y, si no hay forma de saberlo, el renglón es un error.
- **Números:** punto decimal; se aceptan `$` y comas de miles.
"""

import csv
import io
import re
import unicodedata
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.analytics.portfolio import ZERO, TransactionType
from app.services.portfolio import Draft, ImportRow

MAX_ROWS = 5_000

COLUMNS: dict[str, str] = {
    "fecha": "date",
    "date": "date",
    "tipo": "type",
    "type": "type",
    "ticker": "symbol",
    "symbol": "symbol",
    "simbolo": "symbol",
    "cantidad": "quantity",
    "quantity": "quantity",
    "shares": "quantity",
    "acciones": "quantity",
    "precio": "price",
    "price": "price",
    "comision": "fees",
    "comisiones": "fees",
    "fees": "fees",
    "commission": "fees",
    "monto": "amount",
    "amount": "amount",
    "notas": "notes",
    "notes": "notes",
}
TYPES: dict[str, TransactionType] = {
    "compra": "buy",
    "buy": "buy",
    "venta": "sell",
    "sell": "sell",
    "dividendo": "dividend",
    "dividend": "dividend",
    "deposito": "deposit",
    "deposit": "deposit",
    "retiro": "withdrawal",
    "withdrawal": "withdrawal",
}
TYPE_NAMES = "compra, venta, dividendo, depósito o retiro"
_NUMBER = re.compile(r"^-?(\d+|\d{1,3}(,\d{3})+)?(\.\d+)?$")
_SLASHED = re.compile(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$")

DateOrder = Literal["dmy", "mdy"]


class InvalidFile(ValueError):
    """El archivo completo no se puede leer (sin encabezado, demasiado largo…)."""


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFD", text.strip().lower())
    return "".join(c for c in plain if not unicodedata.combining(c))


def _date_order(values: Sequence[str]) -> DateOrder | None:
    """Orden de las fechas con diagonales, si algún día mayor que 12 lo delata."""
    pairs = [(int(m[1]), int(m[2])) for v in values if (m := _SLASHED.match(v))]
    day_first = any(a > 12 for a, _ in pairs)
    month_first = any(b > 12 for _, b in pairs)
    if day_first == month_first:  # ninguna pista, o pistas contradictorias
        return None
    return "dmy" if day_first else "mdy"


def _parse_date(text: str, order: DateOrder | None) -> date:
    if not text:
        raise ValueError("Falta la fecha")
    if match := _SLASHED.match(text):
        if order is None:
            raise ValueError(f"Fecha ambigua: {text}. Usa AAAA-MM-DD")
        first, second, year = int(match[1]), int(match[2]), int(match[3])
        day, month = (first, second) if order == "dmy" else (second, first)
    else:
        parts = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", text)
        if parts is None:
            raise ValueError(f"Fecha inválida: {text}. Usa AAAA-MM-DD")
        year, month, day = int(parts[1]), int(parts[2]), int(parts[3])
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise ValueError(f"Fecha inválida: {text}") from exc


def _parse_number(text: str, label: str) -> Decimal | None:
    clean = text.replace("$", "").replace(" ", "").replace(" ", "")
    if not clean:
        return None
    if not _NUMBER.match(clean):
        raise ValueError(f"Número inválido en {label}: {text}")
    try:
        return Decimal(clean.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError(f"Número inválido en {label}: {text}") from exc


def _parse_row(cells: Mapping[str, str], order: DateOrder | None) -> Draft:
    kind = TYPES.get(_fold(cells.get("type", "")))
    if kind is None:
        raise ValueError(f"Tipo desconocido: {cells.get('type') or '(vacío)'}. Usa {TYPE_NAMES}")
    quantity = _parse_number(cells.get("quantity", ""), "cantidad")
    amount = _parse_number(cells.get("amount", ""), "monto")
    # Muchos estados de cuenta traen las ventas y los retiros en negativo.
    if kind == "sell" and quantity is not None:
        quantity = abs(quantity)
    if kind == "withdrawal" and amount is not None:
        amount = abs(amount)
    fees = _parse_number(cells.get("fees", ""), "comisión")
    return Draft(
        type=kind,
        date=_parse_date(cells.get("date", ""), order),
        symbol=cells.get("symbol") or None,
        quantity=quantity,
        price=_parse_number(cells.get("price", ""), "precio"),
        fees=abs(fees) if fees is not None else ZERO,
        amount=amount,
        notes=cells.get("notes") or None,
    )


def parse_csv(text: str) -> list[ImportRow]:
    """Renglones del archivo, cada uno con su captura o su error. Los vacíos se saltan."""
    text = text.removeprefix("﻿")
    header_line = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max(",;\t", key=header_line.count)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        lines = [
            (reader.line_num, [c.strip() for c in cells])
            for cells in reader
            if any(c.strip() for c in cells)
        ]
    except csv.Error as exc:
        raise InvalidFile(f"No se pudo leer el CSV: {exc}") from exc
    if not lines:
        raise InvalidFile("El archivo está vacío")
    if len(lines) - 1 > MAX_ROWS:
        raise InvalidFile(f"El archivo tiene más de {MAX_ROWS} renglones")
    header = [COLUMNS.get(_fold(name)) for name in lines[0][1]]
    missing = [name for name, key in (("fecha", "date"), ("tipo", "type")) if key not in header]
    if missing:
        raise InvalidFile(
            f"Falta la columna {' y '.join(missing)} en el encabezado. "
            "Columnas: fecha, tipo, ticker, cantidad, precio, comision, monto, notas"
        )
    records = [
        (line, {key: value for key, value in zip(header, cells, strict=False) if key})
        for line, cells in lines[1:]
    ]
    order = _date_order([cells.get("date", "") for _, cells in records])
    rows = []
    for line, cells in records:
        try:
            rows.append(ImportRow(line, _parse_row(cells, order)))
        except ValueError as exc:
            rows.append(ImportRow(line, None, str(exc)))
    return rows
