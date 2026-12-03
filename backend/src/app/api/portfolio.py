"""Portafolio: posiciones, ganancias y transacciones (módulo M, PLAN.md 1.15).

`GET /portfolio` y `GET /portfolio/transactions` solo leen lo guardado; los precios se descargan
al capturar un ticker y después los mantienen al día los jobs.
"""

from datetime import date
from typing import Any

import pandas as pd
from fastapi import APIRouter, HTTPException, status

from app.analytics import portfolio as pf
from app.analytics import risk
from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.schemas import (
    ImportIn,
    ImportOut,
    ImportRowOut,
    MetricOut,
    PortfolioOut,
    PortfolioTotals,
    PositionOut,
    TransactionIn,
    TransactionOut,
)
from app.services import company_data as cd
from app.services import portfolio as svc
from app.services.portfolio_csv import InvalidFile, parse_csv

router = APIRouter(prefix="/portfolio", tags=["portafolio"])

NA_SHORT = "menos de un año de historia"
DAYS_PER_YEAR = 365.25


def _ratio(part: float, whole: float) -> float | None:
    return part / whole if whole > 0 else None


def position_out(state: svc.State, pos: pf.Position, total: float) -> PositionOut:
    """Posición a precio de hoy. `total`: valor del portafolio con efectivo."""
    inst = state.instruments[pos.symbol]
    closes = (
        state.closes[pos.symbol].dropna()
        if pos.symbol in state.closes.columns
        else pd.Series(dtype="float64")
    )
    quantity, cost = float(pos.quantity), float(pos.cost)
    price: float | None = None
    if not closes.empty:
        price = float(closes.iloc[-1])
    elif quantity > 0:
        # Sin cierres, el de la última operación: el mismo que usa la serie del portafolio.
        price = float([m for m in state.ledger.moves if m.symbol == pos.symbol][-1].price)
    value = quantity * (price or 0.0)
    unrealized = value - cost
    realized, dividends = float(pos.realized), float(pos.dividends)
    return PositionOut(
        ticker=pos.symbol,
        name=inst.name,
        type="etf" if inst.type == "etf" else "stock",
        sector=state.sectors.get(pos.symbol),
        quantity=quantity,
        avg_cost=float(pos.avg_cost) if pos.avg_cost is not None else None,
        cost=cost,
        price=price,
        price_date=closes.index[-1].date() if not closes.empty else None,
        change_1d=float(closes.iloc[-1] / closes.iloc[-2] - 1) if len(closes) > 1 else None,
        value=value,
        weight=_ratio(value, total) if quantity > 0 else None,
        unrealized=unrealized,
        unrealized_pct=_ratio(unrealized, cost),
        realized=realized,
        dividends=dividends,
        total=unrealized + realized + dividends,
        opened=pos.opened,
    )


def _day_change(state: svc.State) -> tuple[float | None, float | None]:
    """Ganancia y rendimiento de la última sesión, sin contar lo que entró o salió ese día."""
    last, history = state.last_session, state.history
    if last is None or last not in history.index:
        return None, None
    i = int(history.index.searchsorted(last))
    today = history.iloc[i]
    before = float(history["value"].iloc[i - 1]) if i > 0 else 0.0
    change = float(today["value"] + today["withdrawals"] - today["contributions"]) - before
    return change, None if pd.isna(today["ret"]) else float(today["ret"])


def _totals(state: svc.State) -> PortfolioTotals:
    history, ledger = state.history, state.ledger
    last = history.iloc[-1]
    cost = float(sum((p.cost for p in ledger.positions.values()), pf.ZERO))
    value, market = float(last["value"]), float(last["market"])
    deposits = float(sum((a for _, a in ledger.deposits), pf.ZERO))
    implicit = float(history["implicit"].sum())
    withdrawals = float(history["withdrawals"].sum())
    net = deposits + implicit - withdrawals
    twr = float(state.index.iloc[-1]) / 100 - 1
    years = (state.index.index[-1] - state.index.index[0]).days / DAYS_PER_YEAR
    long_enough = years >= 1
    xirr = pf.xirr(pf.history_flows(history)) if long_enough else None
    day_change, day_pct = _day_change(state)
    return PortfolioTotals(
        value=value,
        market_value=market,
        cash=float(last["cash"]),
        cost=cost,
        unrealized=market - cost,
        unrealized_pct=_ratio(market - cost, cost),
        realized=float(sum((p.realized for p in ledger.positions.values()), pf.ZERO)),
        dividends=float(sum((p.dividends for p in ledger.positions.values()), pf.ZERO)),
        gain=value - net,
        deposits=deposits,
        implicit=implicit,
        withdrawals=withdrawals,
        net_contributed=net,
        day_change=day_change,
        day_change_pct=day_pct,
        twr=MetricOut(value=twr),
        twr_annualized=MetricOut(
            value=risk.cagr(100.0, 100.0 * (1 + twr), years) if long_enough else None,
            na_reason=None if long_enough else NA_SHORT,
        ),
        xirr=MetricOut(
            value=xirr,
            na_reason=None
            if xirr is not None
            else (NA_SHORT if not long_enough else "los flujos no tienen una tasa que los iguale"),
        ),
    )


def _money(value: float) -> str:
    return f"${value:,.2f}"


@router.get("", response_model=PortfolioOut, summary="Posiciones, efectivo y ganancias (módulo M)")
def portfolio(session: SessionDep) -> PortfolioOut:
    state = svc.load_state(session)
    if state.history.empty:
        return PortfolioOut(
            as_of=None,
            since=None,
            transactions=0,
            totals=None,
            positions=[],
            closed=[],
            warnings=[],
        )
    totals = _totals(state)
    rows = [position_out(state, p, totals.value) for p in state.ledger.positions.values()]
    warnings = list(state.warnings)
    if totals.implicit > 0:
        warnings.append(
            f"Las compras superaron el efectivo registrado por {_money(totals.implicit)}. Esa "
            "diferencia cuenta como aportación el día de cada compra; si registras los "
            "depósitos, se ajusta sola."
        )
    if odd := len(svc.price_notes(session, state)):
        warnings.append(
            f"{odd} {'transacción tiene' if odd == 1 else 'transacciones tienen'} un precio "
            "fuera del rango de su día. Revísalas en Transacciones."
        )
    last = state.last_session
    return PortfolioOut(
        as_of=last.date() if last is not None else None,
        since=state.stored[0].row.date,
        transactions=len(state.stored),
        totals=totals,
        positions=sorted((r for r in rows if r.quantity > 0), key=lambda r: -r.value),
        closed=sorted((r for r in rows if r.quantity <= 0), key=lambda r: r.ticker),
        warnings=warnings,
    )


# --- Transacciones -----------------------------------------------------------------------


def _cash(tx: pf.Transaction) -> float:
    if tx.type in svc.TRADES:
        gross = (tx.quantity or pf.ZERO) * (tx.price or pf.ZERO)
        return float(gross - tx.fees if tx.type == "sell" else -(gross + tx.fees))
    amount = tx.amount or pf.ZERO
    return float(-amount if tx.type == "withdrawal" else amount)


def _opt(value: Any) -> float | None:
    return None if value is None else float(value)


def _transactions(session: SessionDep) -> list[TransactionOut]:
    state = svc.load_state(session)
    notes = svc.price_notes(session, state)
    out = []
    for s in reversed(state.stored):
        tx = s.tx
        factor = (
            pf.split_factor(state.splits.get(tx.symbol, []), tx.date)
            if tx.symbol and tx.type in svc.TRADES
            else 1
        )
        out.append(
            TransactionOut(
                id=tx.id,
                type=tx.type,
                date=tx.date,
                ticker=tx.symbol,
                name=s.instrument.name if s.instrument else None,
                quantity=_opt(tx.quantity),
                price=_opt(tx.price),
                fees=float(tx.fees),
                amount=_opt(tx.amount),
                cash=_cash(tx),
                split_factor=float(factor),
                realized=_opt(state.ledger.realized.get(tx.id)),
                notes=s.row.notes,
                warning=notes.get(tx.id),
            )
        )
    return out


@router.get(
    "/transactions",
    response_model=list[TransactionOut],
    summary="Transacciones, de la más reciente a la más antigua",
)
def list_transactions(session: SessionDep) -> list[TransactionOut]:
    return _transactions(session)


def _save(
    body: TransactionIn,
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
    transaction_id: int | None = None,
) -> TransactionOut:
    draft = svc.Draft(
        type=body.type,
        date=body.date,
        symbol=body.ticker,
        quantity=body.quantity,
        price=body.price,
        fees=body.fees,
        amount=body.amount,
        notes=body.notes,
    )
    try:
        saved = svc.save(session, providers, draft, now, transaction_id)
    except (svc.TransactionNotFound, cd.NoData) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except svc.InvalidTransaction as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return next(t for t in _transactions(session) if t.id == saved)


@router.post(
    "/transactions",
    response_model=TransactionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Registra una transacción (descarga los precios del ticker si faltan)",
)
def create_transaction(
    body: TransactionIn, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> TransactionOut:
    return _save(body, session, providers, now)


@router.put(
    "/transactions/{transaction_id}",
    response_model=TransactionOut,
    summary="Corrige una transacción",
)
def update_transaction(
    transaction_id: int,
    body: TransactionIn,
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
) -> TransactionOut:
    return _save(body, session, providers, now, transaction_id)


@router.delete(
    "/transactions/{transaction_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borra una transacción",
)
def delete_transaction(transaction_id: int, session: SessionDep) -> None:
    try:
        svc.remove(session, transaction_id)
    except svc.TransactionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except svc.InvalidTransaction as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# --- Importación -------------------------------------------------------------------------


def _import_row(row: svc.ImportRow) -> ImportRowOut:
    d = row.draft
    day: date | None = d.date if d else None
    return ImportRowOut(
        line=row.line,
        status="error" if row.error else "duplicate" if row.duplicate else "new",
        error=row.error,
        type=d.type if d else None,
        date=day,
        ticker=d.symbol if d else None,
        quantity=_opt(d.quantity) if d else None,
        price=_opt(d.price) if d else None,
        fees=_opt(d.fees) if d else None,
        amount=_opt(d.amount) if d else None,
        notes=d.notes if d else None,
    )


def _import_out(result: svc.ImportResult) -> ImportOut:
    return ImportOut(
        rows=[_import_row(r) for r in result.rows],
        new=sum(r.is_new for r in result.rows),
        duplicates=sum(r.duplicate and r.error is None for r in result.rows),
        errors=result.errors,
        imported=result.imported,
        pending_tickers=result.pending,
    )


def _rows(body: ImportIn) -> list[svc.ImportRow]:
    try:
        return parse_csv(body.csv)
    except InvalidFile as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/import/preview", response_model=ImportOut, summary="Revisa un CSV sin guardar nada")
def preview_import(body: ImportIn, session: SessionDep, now: NowDep) -> ImportOut:
    return _import_out(svc.check_import(session, _rows(body), now))


@router.post(
    "/import",
    response_model=ImportOut,
    summary="Importa un CSV: todos los renglones nuevos, o ninguno si hay errores",
)
def import_transactions(
    body: ImportIn, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> ImportOut:
    return _import_out(svc.commit_import(session, providers, _rows(body), now))
