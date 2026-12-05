"""Portafolio: captura y validación de transacciones, y lectura del estado (PLAN.md 1.15).

Solo se guardan las transacciones. Posiciones, efectivo, dividendos y rendimiento se calculan en
cada consulta con `analytics.portfolio` y los precios, splits y dividendos guardados, así que una
corrección o un split nuevo se refleja solo.

Al capturar un ticker se descargan sus precios (si faltan): sin splits no se puede saber si una
venta excede lo que había. Las posiciones abiertas entran a los jobs diarios como la lista de
interés y los tickers con alerta propia (`tracked_instruments`).
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import cached_property

import pandas as pd
from sqlalchemy import exists, select, tuple_
from sqlalchemy.orm import Session

from app.analytics import portfolio as pf
from app.analytics.portfolio import Transaction, TransactionType
from app.core.market_calendar import NEW_YORK
from app.db.models import (
    AlertRule,
    CompanyProfile,
    CorporateAction,
    Instrument,
    PortfolioTransaction,
    PriceDaily,
)
from app.normalization.sectors import sector_for
from app.providers.registry import Providers
from app.services import company_data as cd
from app.services.peers import ensure_profile
from app.services.watchlist import watchlist_instruments

TRADES: tuple[TransactionType, ...] = ("buy", "sell")
MAX_VALUE = Decimal(10) ** 11
QUANTITY_STEP = Decimal("0.00000001")
MONEY_STEP = Decimal("0.000001")
MAX_NOTES = 500
EARLIEST = date(1962, 1, 1)
# Margen sobre el rango del día antes de avisar que un precio no cuadra.
PRICE_MARGIN = 0.05
# Días previos a la primera operación que se leen, para tener el cierre de la sesión anterior.
LOOKBACK = timedelta(days=15)
ETF_SECTOR = "ETF y fondos"


class TransactionNotFound(LookupError):
    pass


class InvalidTransaction(ValueError):
    """Datos incompletos o incoherentes; el mensaje se muestra tal cual."""


@dataclass(frozen=True)
class Draft:
    """Transacción capturada, antes de guardarse."""

    type: TransactionType
    date: date
    symbol: str | None = None
    quantity: Decimal | None = None
    price: Decimal | None = None
    fees: Decimal = pf.ZERO
    amount: Decimal | None = None
    notes: str | None = None


def _number(value: Decimal | None, label: str, step: Decimal, *, positive: bool) -> Decimal:
    if value is None or not value.is_finite():
        raise InvalidTransaction(f"Falta {label}")
    if abs(value) >= MAX_VALUE:
        raise InvalidTransaction(f"{label.capitalize()} fuera de rango")
    number = value.quantize(step)
    if number < 0 or (positive and number == 0):
        raise InvalidTransaction(f"{label.capitalize()} debe ser mayor que 0")
    return number


def clean(draft: Draft, now: datetime) -> Draft:
    """Normaliza y valida una captura por sí sola (sin ver las demás transacciones)."""
    today = now.astimezone(NEW_YORK).date()
    if draft.date > today:
        raise InvalidTransaction("La fecha es futura")
    if draft.date < EARLIEST:
        raise InvalidTransaction(f"La fecha es anterior a {EARLIEST.year}")
    notes = " ".join((draft.notes or "").split()) or None
    if notes and len(notes) > MAX_NOTES:
        raise InvalidTransaction(f"Las notas tienen más de {MAX_NOTES} caracteres")
    if draft.type in ("deposit", "withdrawal"):
        if draft.symbol:
            raise InvalidTransaction("Un depósito o retiro no lleva ticker")
        amount = _number(draft.amount, "el monto", MONEY_STEP, positive=True)
        return Draft(draft.type, draft.date, amount=amount, notes=notes)
    if not draft.symbol:
        raise InvalidTransaction("Falta el ticker")
    try:
        symbol = cd.normalize_symbol(draft.symbol)
    except cd.InvalidSymbol as exc:
        raise InvalidTransaction(str(exc)) from exc
    if draft.type == "dividend":
        # Cero es válido: un dividendo calculado que en realidad no se cobró.
        amount = _number(draft.amount, "el monto", MONEY_STEP, positive=False)
        return Draft("dividend", draft.date, symbol, amount=amount, notes=notes)
    return Draft(
        draft.type,
        draft.date,
        symbol,
        quantity=_number(draft.quantity, "la cantidad", QUANTITY_STEP, positive=True),
        price=_number(draft.price, "el precio", MONEY_STEP, positive=False),
        fees=_number(draft.fees, "la comisión", MONEY_STEP, positive=False),
        notes=notes,
    )


# --- Lectura -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Stored:
    row: PortfolioTransaction
    instrument: Instrument | None

    @cached_property
    def tx(self) -> Transaction:
        r = self.row
        kind: TransactionType = r.type  # type: ignore[assignment]
        return Transaction(
            id=r.id,
            type=kind,
            date=r.date,
            symbol=self.instrument.symbol if self.instrument else None,
            quantity=r.quantity,
            price=r.price,
            fees=r.fees,
            amount=r.amount,
        )


def stored_transactions(session: Session) -> list[Stored]:
    """Todas las transacciones, de la más antigua a la más reciente."""
    rows = session.execute(
        select(PortfolioTransaction, Instrument)
        .outerjoin(Instrument, Instrument.id == PortfolioTransaction.instrument_id)
        .order_by(PortfolioTransaction.date, PortfolioTransaction.id)
    )
    return [Stored(row, inst) for row, inst in rows]


@dataclass(frozen=True)
class Actions:
    splits: dict[str, list[tuple[date, Decimal]]]
    dividends: dict[str, list[tuple[date, Decimal]]]


def corporate_actions(session: Session, symbols: Iterable[str]) -> Actions:
    splits: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    dividends: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    rows = session.execute(
        select(Instrument.symbol, CorporateAction.type, CorporateAction.date, CorporateAction.value)
        .join(CorporateAction, CorporateAction.instrument_id == Instrument.id)
        .where(Instrument.symbol.in_(set(symbols)))
        .order_by(CorporateAction.date)
    )
    for symbol, kind, day, value in rows:
        # `str` da la representación corta del float (0.1 y no 0.1000000000000000055…).
        (splits if kind == "split" else dividends)[symbol].append((day, Decimal(str(value))))
    return Actions(dict(splits), dict(dividends))


def build_ledger(session: Session, transactions: Sequence[Transaction]) -> pf.Ledger:
    actions = corporate_actions(session, {t.symbol for t in transactions if t.symbol})
    return pf.replay(transactions, actions.splits, actions.dividends)


def load_closes(
    session: Session, symbols: Sequence[str], since: date, *, adjusted: bool = False
) -> pd.DataFrame:
    """Cierres por fecha y ticker: ajustados por splits, o también por dividendos."""
    column = PriceDaily.adj_close if adjusted else PriceDaily.close
    rows = session.execute(
        select(PriceDaily.date, Instrument.symbol, column)
        .join(Instrument, Instrument.id == PriceDaily.instrument_id)
        .where(Instrument.symbol.in_(symbols), PriceDaily.date >= since)
    ).all()
    if not rows:
        return pd.DataFrame(index=pd.DatetimeIndex([]))
    frame = pd.DataFrame(rows, columns=["date", "symbol", "close"])
    frame["date"] = pd.to_datetime(frame["date"])
    return frame.pivot(index="date", columns="symbol", values="close").sort_index()


@dataclass
class State:
    """Portafolio reconstruido con todo lo guardado."""

    stored: list[Stored]
    ledger: pf.Ledger
    instruments: dict[str, Instrument]
    sectors: dict[str, str | None]
    splits: dict[str, list[tuple[date, Decimal]]]
    dividends: dict[str, list[tuple[date, Decimal]]]  # por acción de hoy
    closes: pd.DataFrame  # ajustados por splits
    benchmark: pd.Series  # SPY con dividendos; vacía si no hay precios
    history: pd.DataFrame
    warnings: list[str] = field(default_factory=list)

    @property
    def calendar(self) -> pd.DatetimeIndex:
        return pd.DatetimeIndex(self.benchmark.index)

    @cached_property
    def index(self) -> pd.Series:
        return pf.twr_index(self.history, self.calendar)

    @property
    def open_symbols(self) -> list[str]:
        return [s for s, p in self.ledger.positions.items() if p.quantity > 0]

    @property
    def last_session(self) -> pd.Timestamp | None:
        """Último cierre guardado de las posiciones abiertas (o del benchmark si no hay)."""
        opened = [s for s in self.open_symbols if s in self.closes.columns]
        days = self.closes[opened].dropna(how="all").index if opened else self.calendar
        return pd.Timestamp(days[-1]) if len(days) else None


def _sectors(session: Session, instruments: Iterable[Instrument]) -> dict[str, str | None]:
    items = list(instruments)
    profiles = {
        p.instrument_id: p
        for p in session.scalars(
            select(CompanyProfile).where(CompanyProfile.instrument_id.in_([i.id for i in items]))
        )
    }
    out: dict[str, str | None] = {}
    for inst in items:
        profile = profiles.get(inst.id)
        if inst.type == "etf":
            out[inst.symbol] = ETF_SECTOR
        else:
            out[inst.symbol] = sector_for(profile.industry, profile.sic) if profile else None
    return out


def _quantity(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.0001')).normalize():f}"


def describe_oversell(issue: pf.Oversell) -> str:
    held = max(issue.held, pf.ZERO)
    had = "no tenías ninguna" if held == 0 else f"solo tenías {_quantity(held)}"
    return (
        f"La venta de {_quantity(issue.requested)} {issue.symbol} del {issue.date.isoformat()} "
        f"excede la posición: {had}"
    )


def load_state(session: Session) -> State:
    stored = stored_transactions(session)
    instruments = {s.instrument.symbol: s.instrument for s in stored if s.instrument}
    transactions = [s.tx for s in stored]
    actions = corporate_actions(session, instruments)
    ledger = pf.replay(transactions, actions.splits, actions.dividends)
    since = (transactions[0].date if transactions else date.today()) - LOOKBACK
    closes = load_closes(session, list(instruments), since)
    bench = load_closes(session, [cd.BENCHMARK], since, adjusted=True)
    benchmark = bench[cd.BENCHMARK] if not bench.empty else pd.Series(dtype="float64")
    state = State(
        stored=stored,
        ledger=ledger,
        instruments=instruments,
        sectors=_sectors(session, instruments.values()),
        splits=actions.splits,
        dividends=actions.dividends,
        closes=closes,
        benchmark=benchmark,
        history=pf.build_history(ledger, closes, pd.DatetimeIndex(benchmark.index)),
    )
    state.warnings += [describe_oversell(o) for o in ledger.oversells]
    last = state.last_session
    stale: list[str] = []
    for symbol in state.open_symbols:
        col = closes[symbol].dropna() if symbol in closes.columns else pd.Series(dtype="float64")
        if col.empty:
            state.warnings.append(f"{symbol} no tiene precios: vale lo que costó la última compra")
        elif last is not None and col.index[-1] < last:
            day = pd.Timestamp(col.index[-1]).date()
            stale.append(f"{symbol} ({day.isoformat()})")
    if stale:
        state.warnings.append(f"Precios de un cierre anterior: {', '.join(stale)}")
    return state


def price_notes(session: Session, state: State) -> dict[int, str]:
    """Operaciones cuyo precio no cabe en el rango de ese día (sin ajustar por splits).

    Casi siempre es un error de captura o un precio ya ajustado por un split posterior. Si el
    día no tiene precios (fin de semana, antes del historial) no se revisa.
    """
    trades = [s for s in state.stored if s.instrument and s.row.type in TRADES]
    if not trades:
        return {}
    keys = {(s.row.instrument_id, s.row.date) for s in trades}
    bars = {
        (iid, day): (low if low is not None else close, high if high is not None else close)
        for iid, day, low, high, close in session.execute(
            select(
                PriceDaily.instrument_id,
                PriceDaily.date,
                PriceDaily.low,
                PriceDaily.high,
                PriceDaily.close,
            ).where(tuple_(PriceDaily.instrument_id, PriceDaily.date).in_(keys))
        )
    }
    notes: dict[int, str] = {}
    for s in trades:
        assert s.instrument is not None
        bar = bars.get((s.row.instrument_id, s.row.date))  # type: ignore[arg-type]
        if bar is None or s.row.price is None:
            continue
        factor = float(pf.split_factor(state.splits.get(s.instrument.symbol, []), s.row.date))
        low, high = bar[0] * factor, bar[1] * factor
        if low * (1 - PRICE_MARGIN) <= float(s.row.price) <= high * (1 + PRICE_MARGIN):
            continue
        note = f"El precio no está en el rango de ese día (${low:,.2f} a ${high:,.2f})"
        if factor != 1:
            note += ". Captura la cantidad y el precio de entonces, sin ajustar por splits"
        notes[s.row.id] = note
    return notes


# --- Captura -----------------------------------------------------------------------------


def prepare_instrument(
    session: Session, providers: Providers, symbol: str, now: datetime
) -> Instrument:
    """Instrumento con precios, splits y dividendos guardados. `NoData` si no hay precios."""
    inst = cd.ensure_instrument(session, providers, symbol, now)
    cd.ensure_prices(session, providers, inst, now)
    ensure_profile(session, providers, inst, now)  # industria → sector
    bench = cd.ensure_instrument(session, providers, cd.BENCHMARK, now)
    with suppress(cd.NoData):  # sin benchmark no hay comparación, pero sí portafolio
        cd.ensure_prices(session, providers, bench, now)
    return inst


def _new_oversells(
    session: Session, before: Sequence[Transaction], after: Sequence[Transaction]
) -> list[pf.Oversell]:
    """Ventas que quedan descubiertas por el cambio (no las que ya lo estaban)."""
    known = {o.transaction_id for o in build_ledger(session, before).oversells}
    return [o for o in build_ledger(session, after).oversells if o.transaction_id not in known]


def _as_transaction(draft: Draft, id_: int) -> Transaction:
    return Transaction(
        id=id_,
        type=draft.type,
        date=draft.date,
        symbol=draft.symbol,
        quantity=draft.quantity,
        price=draft.price,
        fees=draft.fees,
        amount=draft.amount,
    )


# Id provisional de lo que aún no se guarda: mayor que cualquiera de la base.
NEW_ID = 2**31


def get_transaction(session: Session, transaction_id: int) -> PortfolioTransaction:
    row = session.get(PortfolioTransaction, transaction_id)
    if row is None:
        raise TransactionNotFound(f"No existe la transacción {transaction_id}")
    return row


def save(
    session: Session,
    providers: Providers,
    draft: Draft,
    now: datetime,
    transaction_id: int | None = None,
) -> int:
    """Crea la transacción, o reemplaza la de `transaction_id`. Devuelve su id.

    Lanza `InvalidTransaction` si los datos no cuadran o si alguna venta queda descubierta, y
    `cd.NoData` si el ticker no tiene precios.
    """
    row = get_transaction(session, transaction_id) if transaction_id is not None else None
    draft = clean(draft, now)
    inst = prepare_instrument(session, providers, draft.symbol, now) if draft.symbol else None
    before = [s.tx for s in stored_transactions(session)]
    kept = [t for t in before if t.id != transaction_id]
    changed = _as_transaction(draft, transaction_id if transaction_id is not None else NEW_ID)
    if issues := _new_oversells(session, before, [*kept, changed]):
        raise InvalidTransaction(describe_oversell(issues[0]))
    row = row or PortfolioTransaction()
    _fill(row, draft, inst)
    row.updated_at = now
    session.add(row)
    session.commit()
    return row.id


def _fill(row: PortfolioTransaction, draft: Draft, inst: Instrument | None) -> None:
    # Primero el id: leerlo puede disparar un flush, y la fila a medias no cumple su CHECK.
    row.instrument_id = inst.id if inst else None
    row.type = draft.type
    row.date = draft.date
    row.quantity = draft.quantity
    row.price = draft.price
    row.fees = draft.fees
    row.amount = draft.amount
    row.notes = draft.notes


def remove(session: Session, transaction_id: int) -> None:
    row = get_transaction(session, transaction_id)
    before = [s.tx for s in stored_transactions(session)]
    if issues := _new_oversells(session, before, [t for t in before if t.id != transaction_id]):
        raise InvalidTransaction(f"No se puede borrar. {describe_oversell(issues[0])}")
    session.delete(row)
    session.commit()


# --- Importación -------------------------------------------------------------------------


@dataclass(frozen=True)
class ImportRow:
    line: int
    draft: Draft | None
    error: str | None = None
    duplicate: bool = False

    @property
    def is_new(self) -> bool:
        return self.draft is not None and self.error is None and not self.duplicate


@dataclass
class ImportResult:
    rows: list[ImportRow]
    pending: list[str]  # tickers cuyos precios aún no se descargan
    imported: int = 0

    @property
    def errors(self) -> int:
        return sum(r.error is not None for r in self.rows)


def _key(tx: Transaction | Draft) -> tuple[object, ...]:
    # `Decimal` compara y calcula su hash por valor: 10 y 10.00000000 son la misma llave.
    return (tx.type, tx.date, tx.symbol, tx.quantity, tx.price, tx.fees, tx.amount)


def _without_prices(session: Session, symbols: Iterable[str]) -> list[str]:
    wanted = set(symbols)
    has_prices = exists().where(PriceDaily.instrument_id == Instrument.id)
    known = session.scalars(
        select(Instrument.symbol).where(Instrument.symbol.in_(wanted), has_prices)
    )
    return sorted(wanted - set(known))


def check_import(session: Session, rows: Sequence[ImportRow], now: datetime) -> ImportResult:
    """Valida los renglones del archivo contra lo guardado, sin escribir nada.

    Un renglón idéntico a una transacción guardada es repetido y se omite, así que importar dos
    veces el mismo archivo no duplica nada. Dos renglones iguales dentro del archivo sí cuentan
    como dos operaciones.
    """
    before = [s.tx for s in stored_transactions(session)]
    available: dict[tuple[object, ...], int] = defaultdict(int)
    for tx in before:
        available[_key(tx)] += 1
    checked: list[ImportRow] = []
    for row in rows:
        if row.draft is None or row.error:
            checked.append(row)
            continue
        try:
            draft = clean(row.draft, now)
        except InvalidTransaction as exc:
            checked.append(replace(row, error=str(exc)))
            continue
        duplicate = available[_key(draft)] > 0
        if duplicate:
            available[_key(draft)] -= 1
        checked.append(ImportRow(row.line, draft, duplicate=duplicate))

    pending = _without_prices(
        session, {r.draft.symbol for r in checked if r.is_new and r.draft and r.draft.symbol}
    )
    # Sin sus splits no se puede revisar una venta: los pendientes se validan al descargarlos.
    added = {
        NEW_ID + i: _as_transaction(r.draft, NEW_ID + i)
        for i, r in enumerate(checked)
        if r.is_new and r.draft and r.draft.symbol not in pending
    }
    for issue in _new_oversells(session, before, [*before, *added.values()]):
        # Si la venta descubierta ya estaba guardada, la culpa es de una venta nueva anterior.
        position = issue.transaction_id - NEW_ID
        if position < 0:
            position = next(
                i - NEW_ID
                for i, t in added.items()
                if t.symbol == issue.symbol and t.type == "sell" and t.date <= issue.date
            )
        if checked[position].error is None:
            checked[position] = replace(checked[position], error=describe_oversell(issue))
    return ImportResult(checked, pending)


def commit_import(
    session: Session, providers: Providers, rows: Sequence[ImportRow], now: datetime
) -> ImportResult:
    """Guarda los renglones nuevos, todos o ninguno. Con algún error no se guarda nada."""
    result = check_import(session, rows, now)
    if result.errors:
        return result
    if result.pending:
        missing: dict[str, str] = {}
        for symbol in result.pending:
            try:
                prepare_instrument(session, providers, symbol, now)
            except cd.NoData as exc:
                missing[symbol] = str(exc)
        result = check_import(session, rows, now)
        result.rows = [
            replace(r, error=missing[r.draft.symbol])
            if r.is_new and r.draft and r.draft.symbol in missing
            else r
            for r in result.rows
        ]
        if result.errors:
            return result
    new = [r.draft for r in result.rows if r.is_new and r.draft]
    symbols = {d.symbol for d in new if d.symbol}
    instruments = {
        i.symbol: i
        for i in session.scalars(select(Instrument).where(Instrument.symbol.in_(symbols)))
    }
    for draft in new:
        row = PortfolioTransaction()
        _fill(row, draft, instruments[draft.symbol] if draft.symbol else None)
        session.add(row)
    session.commit()
    result.imported = len(new)
    return result


# --- Jobs --------------------------------------------------------------------------------


def open_instruments(session: Session) -> list[Instrument]:
    """Instrumentos con posición abierta."""
    stored = stored_transactions(session)
    if not stored:
        return []
    ledger = build_ledger(session, [s.tx for s in stored])
    opened = {s for s, p in ledger.positions.items() if p.quantity > 0}
    by_symbol = {s.instrument.symbol: s.instrument for s in stored if s.instrument}
    return [by_symbol[s] for s in sorted(opened)]


def alert_instruments(session: Session) -> list[Instrument]:
    """Tickers con una alerta propia activa (3.2): se actualizan aunque no estén en la lista."""
    return list(
        session.scalars(
            select(Instrument)
            .join(AlertRule, AlertRule.instrument_id == Instrument.id)
            .where(AlertRule.active)
            .distinct()
        )
    )


def tracked_instruments(session: Session) -> list[Instrument]:
    """Lo que los jobs mantienen al día: la lista de interés, las posiciones abiertas y los
    tickers con alerta propia."""
    items = {
        i.symbol: i
        for i in [
            *watchlist_instruments(session),
            *open_instruments(session),
            *alert_instruments(session),
        ]
    }
    return [items[s] for s in sorted(items)]
