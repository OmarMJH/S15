"""Datos de una empresa bajo demanda con caché (PLAN.md 2.3 y 3.7).

La API llama a estas funciones antes de responder: si un dataset falta o está vencido, se
descarga en ese momento. Si todos los proveedores fallan se responde con lo último guardado y
un aviso con su fecha (PLAN.md 5.5).
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.core.market_calendar import last_completed_session
from app.db.models import CompanyProfile, CorporateAction, Financial, Instrument, TickerCatalog
from app.db.upsert import upsert
from app.providers.base import AllProvidersFailed, NotConfigured
from app.providers.registry import Providers
from app.services import freshness
from app.services.fundamentals import (
    FOREIGN_FILERS,
    refresh_fundamentals,
    renormalize_if_stale,
)
from app.services.macro import RISK_FREE_SHORT, refresh_series
from app.services.prices import last_price_date, refresh_prices

log = logging.getLogger(__name__)

BENCHMARK = "SPY"
ETF_SYMBOLS = frozenset(
    {
        "SPY",
        "QQQ",
        "DIA",
        "IWM",
        "XLK",
        "XLF",
        "XLV",
        "XLE",
        "XLI",
        "XLY",
        "XLP",
        "XLU",
        "XLB",
        "XLRE",
        "XLC",
    }
)
CATALOG_MAX_AGE = timedelta(days=7)
FUNDAMENTALS_MAX_AGE = timedelta(hours=24)
MACRO_MAX_AGE = timedelta(hours=24)
_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")


class InvalidSymbol(ValueError):
    pass


class NoData(Exception):
    """No hay datos guardados y no se pudieron descargar."""


def normalize_symbol(raw: str) -> str:
    """Mayúsculas y `.` → `-` (BRK.B → BRK-B, como lo usan la SEC y Yahoo)."""
    symbol = raw.strip().upper().replace(".", "-")
    if not _SYMBOL.match(symbol):
        raise InvalidSymbol(f"Ticker inválido: {raw!r}")
    return symbol


def describe_failure(exc: AllProvidersFailed) -> str:
    """Motivo legible: si falta configuración, lo dice tal cual."""
    for err in exc.errors:
        if isinstance(err, NotConfigured):
            return err.message
    return exc.errors[0].message if exc.errors else "sin proveedores configurados"


# --- Catálogo e instrumentos -------------------------------------------------------------


def ensure_catalog(session: Session, providers: Providers, now: datetime) -> str | None:
    """Refresca el catálogo de la SEC si tiene más de 7 días. Devuelve un aviso si falla."""
    fresh = freshness.get_freshness(session, None, "ticker_catalog")
    if fresh and fresh.last_success_at and now - fresh.last_success_at < CATALOG_MAX_AGE:
        return None
    try:
        result = providers.fundamentals.run(lambda p: p.get_ticker_catalog())
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, None, "ticker_catalog", str(exc))
        session.commit()
        return f"Catálogo de tickers no disponible: {describe_failure(exc)}"
    rows = {e.ticker: e for e in result.value}  # la SEC repite algunos tickers
    upsert(
        session,
        TickerCatalog,
        [
            {"ticker": e.ticker, "cik": e.cik, "name": e.name, "exchange": e.exchange}
            for e in rows.values()
        ],
    )
    freshness.mark_success(session, None, "ticker_catalog", result.provider)
    session.commit()
    return None


def get_instrument(session: Session, symbol: str) -> Instrument | None:
    return session.scalars(select(Instrument).where(Instrument.symbol == symbol)).one_or_none()


def ensure_instrument(
    session: Session, providers: Providers, symbol: str, now: datetime
) -> Instrument:
    """Instrumento del ticker; lo crea con los datos del catálogo de la SEC si no existe.

    Si se creó sin CIK (por ejemplo, antes de configurar SEC_USER_AGENT), lo completa en
    cuanto el catálogo esté disponible.
    """
    inst = get_instrument(session, symbol)
    if inst is not None and (inst.cik is not None or inst.type == "etf"):
        return inst
    entry = session.get(TickerCatalog, symbol)
    if entry is None and symbol not in ETF_SYMBOLS:
        ensure_catalog(session, providers, now)
        entry = session.get(TickerCatalog, symbol)
    if inst is not None:
        if entry is not None:
            inst.cik = entry.cik
            inst.name = inst.name or entry.name
            inst.exchange = inst.exchange or entry.exchange
            session.commit()
        return inst
    upsert(
        session,
        Instrument,
        [
            {
                "symbol": symbol,
                "type": "etf" if symbol in ETF_SYMBOLS else "stock",
                "name": entry.name if entry else None,
                "cik": entry.cik if entry else None,
                "exchange": entry.exchange if entry else None,
            }
        ],
    )
    session.commit()
    inst = get_instrument(session, symbol)
    assert inst is not None
    return inst


# --- Datasets ----------------------------------------------------------------------------


def prices_fresh(session: Session, inst: Instrument, now: datetime) -> bool:
    """Ya hay precios del último cierre hábil publicado."""
    last = last_price_date(session, inst.id)
    return last is not None and last >= last_completed_session(now)


def ensure_prices(
    session: Session, providers: Providers, inst: Instrument, now: datetime
) -> list[str]:
    """Precios al día (último cierre hábil publicado). Devuelve avisos si quedan atrasados."""
    last = last_price_date(session, inst.id)
    closed = last_completed_session(now)
    if last is not None and last >= closed:
        return []
    try:
        refresh_prices(session, providers.prices, inst, until=closed)
        session.commit()
        if last is None and last_price_date(session, inst.id) is None:
            # Solo había la sesión en curso (primer día de cotización).
            raise NoData(f"{inst.symbol} todavía no tiene ningún cierre")
        return []
    except AllProvidersFailed as exc:
        session.commit()  # conserva el registro del fallo en data_freshness
        if last is None:
            raise NoData(
                f"No se pudieron obtener precios de {inst.symbol}: {describe_failure(exc)}"
            ) from exc
        return [f"Precios sin actualizar desde {last.isoformat()}: {describe_failure(exc)}"]


@dataclass
class FundamentalsStatus:
    available: bool
    note: str | None = None
    warnings: list[str] = field(default_factory=list)


def _new_split_since(session: Session, inst: Instrument, since: datetime | None) -> bool:
    if since is None:
        return False
    return bool(
        session.scalar(
            select(
                exists().where(
                    CorporateAction.instrument_id == inst.id,
                    CorporateAction.type == "split",
                    CorporateAction.loaded_at > since,
                )
            )
        )
    )


def _missing_cik_reason(session: Session) -> str:
    catalog = freshness.get_freshness(session, None, "ticker_catalog")
    if catalog is not None and catalog.last_success_at is not None:
        return "el ticker no está en el catálogo de la SEC"
    if catalog is not None and catalog.last_error and "SEC_USER_AGENT" in catalog.last_error:
        return "falta SEC_USER_AGENT en .env"
    return "el catálogo de la SEC no se ha podido cargar"


@dataclass(frozen=True)
class FundamentalsDue:
    due: bool  # hay que revisar `submissions`
    split: bool  # hubo un split después de la última normalización: recalcular todo


def fundamentals_due(session: Session, inst: Instrument, since: datetime | None) -> FundamentalsDue:
    """¿Toca revisar fundamentales? Sí, si la última revisión exitosa es anterior a `since`
    (o nunca hubo) o si llegó un split después. Con `since=None` solo cuenta el split."""
    fresh = freshness.get_freshness(session, inst.id, "fundamentals")
    last_ok = fresh.last_success_at if fresh else None
    split = _new_split_since(session, inst, last_ok)
    stale = since is not None and (last_ok is None or last_ok < since)
    return FundamentalsDue(stale or split, split)


def ensure_fundamentals(
    session: Session, providers: Providers, inst: Instrument, now: datetime
) -> FundamentalsStatus:
    """Revisa `submissions` cada 24 h; `companyfacts` solo con filing nuevo o split nuevo."""
    if inst.type == "etf":
        return FundamentalsStatus(False, "Los ETF no tienen estados financieros")
    if inst.cik is None:
        return FundamentalsStatus(False, f"No disponibles: {_missing_cik_reason(session)}")
    warnings: list[str] = []
    check = fundamentals_due(session, inst, now - FUNDAMENTALS_MAX_AGE)
    if check.due:
        try:
            refresh_fundamentals(session, providers.fundamentals, inst, force=check.split)
            session.commit()
        except AllProvidersFailed as exc:
            session.commit()
            warnings.append(f"Fundamentales sin actualizar: {describe_failure(exc)}")
    try:
        if renormalize_if_stale(session, inst, providers.fundamentals):
            session.commit()
    except AllProvidersFailed as exc:
        session.commit()
        warnings.append(f"Fundamentales sin recalcular: {describe_failure(exc)}")

    profile = session.get(CompanyProfile, inst.id)
    if profile is not None and profile.filer_type in FOREIGN_FILERS:
        return FundamentalsStatus(False, f"No disponibles (reporta {profile.filer_type})", warnings)
    has_rows = session.scalar(select(exists().where(Financial.instrument_id == inst.id)))
    if not has_rows:
        reason = (
            warnings[0].removeprefix("Fundamentales sin actualizar: ")
            if warnings
            else "sin datos XBRL"
        )
        return FundamentalsStatus(False, f"No disponibles: {reason}", warnings)
    return FundamentalsStatus(True, None, warnings)


def risk_free_checked_since(
    session: Session, since: datetime, series: str = RISK_FREE_SHORT
) -> bool:
    """La serie de FRED se descargó con éxito a partir de `since`."""
    fresh = freshness.get_freshness(session, None, f"macro:{series}")
    return bool(fresh and fresh.last_success_at and fresh.last_success_at > since)


def ensure_risk_free(
    session: Session, providers: Providers, now: datetime, series: str = RISK_FREE_SHORT
) -> list[str]:
    """Tasa libre de riesgo al día: DTB3 (Sharpe y Sortino) o DGS10 (CAPM y DCF)."""
    if risk_free_checked_since(session, now - MACRO_MAX_AGE, series):
        return []
    try:
        refresh_series(session, providers.macro, series)
        session.commit()
        return []
    except AllProvidersFailed as exc:
        session.commit()
        return [f"Sin tasa libre de riesgo ({series}) actualizada: {describe_failure(exc)}"]


def prices_as_of(session: Session, inst: Instrument) -> datetime | None:
    fresh = freshness.get_freshness(session, inst.id, "prices")
    return fresh.last_success_at if fresh else None


def financials_last_filed(session: Session, inst: Instrument) -> datetime | None:
    value = session.scalar(
        select(func.max(Financial.filed)).where(Financial.instrument_id == inst.id)
    )
    return datetime.combine(value, datetime.min.time()) if value else None
