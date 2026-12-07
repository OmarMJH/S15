"""Jobs programados del worker (PLAN.md 2.3).

"La lista" es la lista de interés más las posiciones abiertas del portafolio y los tickers con
alguna alerta activa (`tracked_instruments`).

- `filings` (diario, 07:00): revisa en la SEC si hay 10-Q/10-K nuevos de la lista.
  `companyfacts` solo se descarga si hay filing nuevo. Al final calcula los estados
  point-in-time que falten (3.3).
- `precios_macro` (días hábiles de NYSE, 18:30): precios de la lista, de los índices y de los 11
  ETFs sectoriales, las series de FRED del dashboard (incluidas DTB3 y DGS10) y el snapshot.
- `analistas_eventos` (diario, 06:00): industria y pares (cada 7 días), recomendaciones,
  sorpresas, calendario, insiders y noticias (Finnhub), precio objetivo, estimados y short
  interest (yfinance) e institucionales (semanal). Califica el sentimiento de los titulares
  nuevos (3.4).
- `cotizaciones` (cada 1 h con el mercado abierto, o el intervalo elegido en la lista):
  precio del momento de la lista de interés y su foto con ese precio (`services.quotes`).
- `mantenimiento` (domingos, 03:00): limpieza de datos vencidos y respaldo con `pg_dump`
  (se conservan los últimos 8, con copia en una carpeta de Windows).

Dentro de cada job, lo que ya está al día no se vuelve a pedir (PLAN.md 3.7). Al final de los
tres primeros se revisan las alertas con lo recién guardado y se mandan por Telegram (3.2).
"""

import logging
from collections.abc import Iterable
from contextlib import suppress
from datetime import time
from typing import Literal

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Instrument
from app.providers.base import AllProvidersFailed, NotConfigured
from app.providers.registry import Providers
from app.services import alerts, app_settings, events, pit, quotes, sentiment, telegram
from app.services import company_data as cd
from app.services.backup import BackupError, run_backup
from app.services.fundamentals import refresh_fundamentals
from app.services.macro import refresh_series
from app.services.market import ALL_SERIES, MARKET_SYMBOLS
from app.services.peers import refresh_watchlist_item
from app.services.portfolio import tracked_instruments
from app.services.refresh import classify
from app.services.retention import cleanup
from app.services.snapshot import load_context, refresh_snapshots
from app.services.watchlist import watchlist_instruments
from app.worker.runner import Job, JobContext, JobOutcome
from app.worker.schedule import Daily, Disabled, DuringSession, Schedule, TradingDays, Weekly

logger = logging.getLogger(__name__)


def daily_symbols(session: Session) -> list[str]:
    """Tickers del job de precios: el benchmark, los índices y ETFs sectoriales del dashboard,
    la lista de interés y las posiciones abiertas del portafolio."""
    symbols = list(dict.fromkeys([cd.BENCHMARK, *MARKET_SYMBOLS]))
    symbols += [i.symbol for i in tracked_instruments(session) if i.symbol not in symbols]
    return symbols


def _only_not_configured(exc: AllProvidersFailed) -> bool:
    return all(isinstance(err, NotConfigured) for err in exc.errors)


def _outcome(stats: dict[str, int], errors: list[str], ok: Iterable[str]) -> JobOutcome:
    if not errors:
        return JobOutcome("success", stats)
    status: Literal["partial", "error"] = "partial" if sum(stats[k] for k in ok) > 0 else "error"
    return JobOutcome(status, stats, "; ".join(errors)[:2000])


def check_alerts(
    session: Session, ctx: JobContext, stats: dict[str, int], errors: list[str]
) -> None:
    """Revisa las alertas y manda las nuevas por Telegram (PLAN.md 3.2).

    Una falla aquí no deshace los datos del job (ya están guardados): queda como parcial.
    """
    try:
        evaluation = alerts.evaluate(session, ctx.now)
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("falló la revisión de alertas")
        errors.append("Alertas: falló la revisión (ver los logs del worker)")
        return
    if evaluation.checked:
        stats["alerts"] = len(evaluation.created)
    delivery = alerts.deliver(session, telegram.from_settings(get_settings()), ctx.now)
    session.commit()
    if delivery.status == "failed":
        errors.append(f"Telegram: {delivery.error}")


def refresh_pit(session: Session, stats: dict[str, int], errors: list[str]) -> None:
    """Estados point-in-time de la lista para el backtesting (3.3); solo calcula los que
    faltan: la primera vez toda la historia (~2 s por empresa), después cada filing nuevo."""
    computed = 0
    for inst in tracked_instruments(session):
        try:
            computed += pit.refresh(session, inst).computed
            session.commit()
        except Exception:
            session.rollback()
            logger.exception("falló el cálculo point-in-time de %s", inst.symbol)
            errors.append(f"{inst.symbol}: falló el cálculo point-in-time (ver los logs)")
    if computed:
        stats["pit"] = computed


def _refresh_split(session: Session, providers: Providers, inst: Instrument) -> None:
    """Un split nuevo cambia el EPS y las acciones de toda la historia: se recalcula ya."""
    if inst.type == "etf" or inst.cik is None:
        return
    if cd.fundamentals_due(session, inst, None).split:
        # Si falla queda en data_freshness y el job de filings lo reintenta.
        with suppress(AllProvidersFailed):
            refresh_fundamentals(session, providers.fundamentals, inst, force=True)
        session.commit()


def prices_and_macro(session: Session, providers: Providers, ctx: JobContext) -> JobOutcome:
    """Precios y tasa libre de riesgo; al final, el snapshot de la lista."""
    stats = {"fresh": 0, "updated": 0, "failed": 0, "not_configured": 0, "snapshots": 0}
    errors: list[str] = []

    for symbol in daily_symbols(session):
        inst = cd.ensure_instrument(session, providers, symbol, ctx.now)
        if cd.prices_fresh(session, inst, ctx.now):
            stats["fresh"] += 1
            continue
        try:
            problems = cd.ensure_prices(session, providers, inst, ctx.now)
        except cd.NoData as exc:
            problems = [str(exc)]
        if problems:
            stats["failed"] += 1
            errors.append(f"{symbol}: {problems[0]}")
        else:
            stats["updated"] += 1
            _refresh_split(session, providers, inst)

    # La API también las refresca al abrir Riesgo o Valoración; si ya se hizo después del
    # horario, basta.
    for series in ALL_SERIES:
        if cd.risk_free_checked_since(session, ctx.slot, series):
            stats["fresh"] += 1
            continue
        try:
            refresh_series(session, providers.macro, series)
            session.commit()
            stats["updated"] += 1
        except AllProvidersFailed as exc:
            session.commit()  # conserva el intento en data_freshness
            if _only_not_configured(exc):
                stats["not_configured"] += 1
            else:
                stats["failed"] += 1
                errors.append(f"{series}: {cd.describe_failure(exc)}")

    stats["snapshots"] = refresh_snapshots(session, tracked_instruments(session), now=ctx.now)
    session.commit()
    check_alerts(session, ctx, stats, errors)
    return _outcome(stats, errors, ("fresh", "updated"))


def filings(session: Session, providers: Providers, ctx: JobContext) -> JobOutcome:
    """Filings nuevos de la lista. Lo revisado después del horario (o de la solicitud) no se
    vuelve a pedir; con filing nuevo se recalculan fundamentales, ratios y snapshot."""
    stats = {
        "fresh": 0,
        "unchanged": 0,
        "updated": 0,
        "skipped": 0,
        "failed": 0,
        "not_configured": 0,
        "snapshots": 0,
    }
    errors: list[str] = []
    changed: list[Instrument] = []

    for item in tracked_instruments(session):
        inst = cd.ensure_instrument(session, providers, item.symbol, ctx.now)  # completa el CIK
        if inst.type == "etf" or inst.cik is None:
            stats["skipped"] += 1
            continue
        check = cd.fundamentals_due(session, inst, ctx.slot)
        if not check.due:
            stats["fresh"] += 1
            continue
        try:
            result = refresh_fundamentals(session, providers.fundamentals, inst, force=check.split)
            session.commit()
        except AllProvidersFailed as exc:
            session.commit()
            if _only_not_configured(exc):
                stats["not_configured"] += 1
            else:
                stats["failed"] += 1
                errors.append(f"{inst.symbol}: {cd.describe_failure(exc)}")
            continue
        if result.status == "updated":
            stats["updated"] += 1
            changed.append(inst)
        elif result.status == "unchanged":
            stats["unchanged"] += 1
        else:
            stats["skipped"] += 1  # 20-F/40-F o sin CIK

    if changed:
        stats["snapshots"] = refresh_snapshots(session, changed, now=ctx.now)
        session.commit()
    refresh_pit(session, stats, errors)
    check_alerts(session, ctx, stats, errors)
    return _outcome(stats, errors, ("fresh", "unchanged", "updated"))


def analysts_and_events(session: Session, providers: Providers, ctx: JobContext) -> JobOutcome:
    """Perfil y pares (cada 7 días), analistas, calendario, insiders, noticias, estimados
    (diario) y propiedad (semanal) de las acciones de la lista. Los ETF no aplican."""
    stats = {
        "fresh": 0,
        "updated": 0,
        "failed": 0,
        "not_configured": 0,
        "snapshots": 0,
        "sentiment_scored": 0,
    }
    errors: list[str] = []
    sentiment_errors: list[str] = []
    changed: list[Instrument] = []
    for inst in tracked_instruments(session):
        if inst.type == "etf":
            continue
        profile = refresh_watchlist_item(session, providers, inst, ctx.now)
        refreshed = events.refresh(session, providers, inst, ctx.now, ages=events.WATCHLIST)
        outcomes = [*profile, *refreshed.values()]
        scoring = sentiment.score_pending(session, inst, providers.sentiment, ctx.now)
        stats["sentiment_scored"] += scoring.scored
        # Desactivado a propósito (NEWS_SENTIMENT=false) no es una falla del job.
        disabled = isinstance(providers.sentiment, sentiment.DisabledSentiment)
        if scoring.warning and not disabled and scoring.warning not in sentiment_errors:
            sentiment_errors.append(scoring.warning)
        status = classify(outcomes)
        if status == "failed":
            stats["failed"] += 1
            errors.append(f"{inst.symbol}: {next(o.warning for o in outcomes if o.warning)}")
        elif status == "not_configured":
            stats["not_configured"] += 1
        elif status == "updated":
            stats["updated"] += 1
        else:
            stats["fresh"] += 1
        # La industria nueva puede cambiar el sector; las noticias, el índice de sentimiento.
        if profile[0].status == "updated" or scoring.scored:
            changed.append(inst)
    stats["snapshots"] = refresh_snapshots(session, changed, now=ctx.now) if changed else 0
    session.commit()
    # Una falla del modelo (sin descarga) es la misma para todos: se reporta una vez.
    errors += sentiment_errors
    check_alerts(session, ctx, stats, errors)
    return _outcome(stats, errors, ("fresh", "updated"))


def intraday_quotes(session: Session, providers: Providers, ctx: JobContext) -> JobOutcome:
    """Cotización del momento de cada ticker de la lista y su foto a ese precio.

    No revisa alertas: siguen siendo de cierre (PLAN.md 3.2)."""
    stats = {"fresh": 0, "updated": 0, "failed": 0}
    errors: list[str] = []
    snapshot_ctx = load_context(session, ctx.now)
    for inst in watchlist_instruments(session):
        outcome = quotes.refresh_quote(session, providers, inst, ctx.now, snapshot_ctx)
        stats[outcome.status] += 1
        if outcome.warning:
            errors.append(f"{inst.symbol}: {outcome.warning}")
    return _outcome(stats, errors, ("fresh", "updated"))


def quotes_schedule(session: Session) -> Schedule:
    minutes = app_settings.quote_interval(session)
    if minutes == 0:
        return Disabled("solo con «Actualizar ahora»; la lista usa el cierre diario")
    return DuringSession(minutes)


def maintenance(session: Session, providers: Providers, ctx: JobContext) -> JobOutcome:
    """Limpieza y respaldo. Si falla el respaldo (o su copia), el job queda parcial."""
    stats: dict[str, object] = dict(cleanup(session, ctx.now))
    settings = get_settings()
    if settings.backup_dir is None:
        stats["backup"] = "sin configurar"
        return JobOutcome("success", stats)
    try:
        result = run_backup(
            database_url=settings.database_url,
            backup_dir=settings.backup_dir,
            copy_dir=settings.backup_copy_dir,
            keep=settings.backup_keep,
            now=ctx.now,
        )
    except BackupError as exc:
        return JobOutcome("partial", stats, f"Respaldo: {exc}")
    stats.update(
        backup=result.file,
        backup_mb=round(result.size_bytes / 1e6, 1),
        backup_copied=result.copied,
        backups_removed=result.removed,
    )
    if result.copy_error:
        return JobOutcome("partial", stats, f"Copia del respaldo: {result.copy_error}")
    return JobOutcome("success", stats)


FILINGS = Job("filings", Daily(time(7, 0)), filings, label="Filings de la SEC")
PRICES_AND_MACRO = Job(
    "precios_macro", TradingDays(time(18, 30)), prices_and_macro, label="Precios y macro"
)
ANALYSTS_AND_EVENTS = Job(
    "analistas_eventos",
    Daily(time(6, 0)),
    analysts_and_events,
    label="Perfil, analistas y eventos",
)
INTRADAY_QUOTES = Job(
    "cotizaciones",
    DuringSession(app_settings.DEFAULT_QUOTE_INTERVAL),
    intraday_quotes,
    label="Cotizaciones de la lista",
    schedule_from=quotes_schedule,
)
MAINTENANCE = Job(
    "mantenimiento", Weekly(6, time(3, 0)), maintenance, label="Mantenimiento", manual=False
)
# En serie y en este orden: los fundamentales nuevos entran al snapshot del job de precios, y
# las cotizaciones van después del cierre (si ya está guardado, no piden nada).
JOBS: tuple[Job, ...] = (
    FILINGS,
    PRICES_AND_MACRO,
    ANALYSTS_AND_EVENTS,
    INTRADAY_QUOTES,
    MAINTENANCE,
)
