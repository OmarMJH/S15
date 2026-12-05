"""Alertas sobre la lista de interés y el portafolio (PLAN.md 1.15, entregable 3.2).

Una regla mira un ticker, la lista de interés, las posiciones abiertas o ambas. Tipos:

- `price`: el cierre queda arriba o abajo de un nivel.
- `sma_cross`: la SMA 50 cruza la SMA 200 (cruce dorado o de la muerte).
- `rsi`: el RSI 14 queda arriba o abajo de un umbral.
- `score`: cambia el F-Score de Piotroski o la zona Z de Altman.
- `earnings`: hay un reporte de resultados dentro de los próximos N días.

Reglas de disparo:

- Se revisan con los datos guardados al terminar los jobs de precios, filings y analistas, o sea
  al cierre del día (no hay datos intradía). Solo corren con WSL abierto (PLAN.md 6.3).
- Avisan por flanco: cuando la condición pasa de no cumplirse a cumplirse, cuando cambia el
  score o cuando aparece un reporte nuevo en la ventana. Mientras siga cumpliéndose no se
  repite; se rearma cuando deja de cumplirse.
- La primera revisión de una regla, o de un ticker que entra a su alcance, solo fija la línea
  base: no avisa de lo que ya se cumplía.
- Con WSL cerrado varios días se revisan todas las sesiones que faltan (un cruce que se deshizo
  también avisa) y se manda un solo mensaje con todo.
"""

import logging
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cached_property
from typing import Any, Literal

import pandas as pd
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.analytics import technical
from app.core.market_calendar import NEW_YORK
from app.db.models import (
    AlertEvent,
    AlertRule,
    AlertState,
    CalendarEvent,
    CorporateAction,
    Instrument,
)
from app.providers.registry import Providers
from app.services import company_data as cd
from app.services import events
from app.services.portfolio import open_instruments
from app.services.prices import last_price_date
from app.services.readers import load_prices
from app.services.snapshot import latest_snapshots, refresh_snapshots
from app.services.telegram import MAX_CHARS, Telegram, TelegramError
from app.services.watchlist import watchlist_instruments

logger = logging.getLogger(__name__)

Kind = Literal["price", "sma_cross", "rsi", "score", "earnings"]
Scope = Literal["ticker", "watchlist", "portfolio", "tracked"]

BOOL_KINDS = frozenset({"price", "sma_cross", "rsi"})
# Tipos que no aplican a ETF (sin estados financieros ni reportes).
STOCK_ONLY = frozenset({"score", "earnings"})
SMA_FAST, SMA_SLOW = 50, 200
RSI_PERIOD = 14
# Avisos sin enviar que se reintentan por Telegram (por fecha de detección).
RESEND_WINDOW = timedelta(days=3)

SCOPE_LABELS: dict[str, str] = {
    "watchlist": "Lista de interés",
    "portfolio": "Portafolio",
    "tracked": "Lista y portafolio",
}
SCORE_LABELS = {"piotroski": "F-Score de Piotroski", "altman_zone": "zona Z de Altman"}
SCORE_DESCRIPTIONS = {
    "piotroski": "Cambia el F-Score de Piotroski",
    "altman_zone": "Cambia la zona Z de Altman",
}
ZONE_LABELS = {"segura": "zona segura", "gris": "zona gris", "peligro": "zona de peligro"}
HOURS = {"bmo": "antes de la apertura", "amc": "después del cierre", "dmh": "durante la sesión"}
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
NA_ETF = "no aplica a ETF"


def fmt_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def usd(value: float) -> str:
    return f"${value:,.2f}"


def _num(value: float) -> str:
    """Umbral sin ceros de más (70, 32.5)."""
    return f"{value:g}"


# --- Descripción de las reglas -------------------------------------------------------------


def describe(kind: str, params: dict[str, Any]) -> str:
    """La condición en palabras, sin el ticker ni el alcance."""
    direction = params.get("direction")
    if kind == "price":
        side = "arriba" if direction == "above" else "abajo"
        return f"Cierra {side} de {usd(float(params['level']))}"
    if kind == "sma_cross":
        if direction == "up":
            return "Cruce dorado: la SMA 50 cruza arriba de la SMA 200"
        return "Cruce de la muerte: la SMA 50 cruza abajo de la SMA 200"
    if kind == "rsi":
        side = "arriba" if direction == "above" else "abajo"
        return f"RSI 14 {side} de {_num(float(params['threshold']))}"
    if kind == "score":
        return SCORE_DESCRIPTIONS[params["score"]]
    days = int(params["days"])
    if days == 1:
        return "Reporte de resultados hoy o mañana"
    return f"Reporte de resultados en los próximos {days} días"


# --- Datos de un instrumento ---------------------------------------------------------------


@dataclass
class InstrumentData:
    """Lo que las reglas leen de un instrumento; se carga una vez por revisión."""

    session: Session
    inst: Instrument
    today: date  # fecha de Nueva York

    @cached_property
    def prices(self) -> pd.DataFrame:
        return load_prices(self.session, self.inst.id)

    @cached_property
    def adj_close(self) -> pd.Series:
        return self.prices["adj_close"]

    @cached_property
    def sma_gap(self) -> pd.Series:
        """(SMA 50 − SMA 200) / SMA 200, sobre el cierre ajustado (como la gráfica)."""
        fast = technical.sma(self.adj_close, SMA_FAST)
        slow = technical.sma(self.adj_close, SMA_SLOW)
        return (fast - slow) / slow

    @cached_property
    def rsi(self) -> pd.Series:
        return technical.rsi(self.adj_close, RSI_PERIOD)

    @cached_property
    def splits(self) -> list[tuple[date, float]]:
        return load_splits(self.session, self.inst.id)

    @cached_property
    def snapshot(self) -> dict[str, Any] | None:
        return latest_snapshots(self.session, [self.inst.id]).get(self.inst.id)

    def next_earnings(self, days: int) -> CalendarEvent | None:
        return self.session.scalars(
            select(CalendarEvent)
            .where(
                CalendarEvent.instrument_id == self.inst.id,
                CalendarEvent.type == "earnings",
                CalendarEvent.date >= self.today,
                CalendarEvent.date <= self.today + timedelta(days=days),
            )
            .order_by(CalendarEvent.date)
            .limit(1)
        ).one_or_none()

    def last_session(self) -> date | None:
        return None if self.prices.empty else self.prices.index[-1].date()


def load_splits(session: Session, instrument_id: int) -> list[tuple[date, float]]:
    rows = session.execute(
        select(CorporateAction.date, CorporateAction.value)
        .where(CorporateAction.instrument_id == instrument_id, CorporateAction.type == "split")
        .order_by(CorporateAction.date)
    ).all()
    return [(d, float(v)) for d, v in rows]


def adjusted_level(session: Session, rule: AlertRule) -> float | None:
    """Nivel de hoy de una alerta de precio, si hubo splits después de capturarlo."""
    if rule.kind != "price" or rule.instrument_id is None:
        return None
    factor = split_factor(load_splits(session, rule.instrument_id), rule.base_date)
    return None if factor == 1.0 else float(rule.params["level"]) / factor


def split_factor(splits: Iterable[tuple[date, float]], since: date | None) -> float:
    """Acciones de hoy por cada acción de `since` (1 sin splits posteriores)."""
    factor = 1.0
    for day, value in splits:
        if since is None or day > since:
            factor *= value
    return factor


# --- Lecturas ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Reading:
    """Lo que vio una regla en una fecha. `state` nulo: no se pudo medir."""

    day: date
    state: Any
    summary: str
    value: float | None = None
    details: dict[str, Any] = field(default_factory=dict)


def _sessions(series: pd.Series, since: date | None) -> list[tuple[date, float]]:
    """(fecha, valor) de las sesiones posteriores a `since`; sin línea base, solo la última.

    Un valor faltante llega como NaN (todavía no hay historia para el indicador).
    """
    if series.empty:
        return []
    picked = series.iloc[-1:] if since is None else series[series.index > pd.Timestamp(since)]
    days = pd.DatetimeIndex(picked.index)
    return [(ts.date(), float(v)) for ts, v in zip(days, picked.to_numpy(), strict=True)]


def _price_readings(rule: AlertRule, data: InstrumentData, since: date | None) -> list[Reading]:
    level_in = float(rule.params["level"])
    factor = split_factor(data.splits, rule.base_date)
    level = level_in / factor
    above = rule.params["direction"] == "above"
    details: dict[str, Any] = {"level": level}
    if factor != 1.0:
        details["level_entered"] = level_in
    return [
        Reading(
            day=day,
            state=close > level if above else close < level,
            summary=f"Cierre de {usd(close)} el {fmt_date(day)}",
            value=close,
            details=details,
        )
        for day, close in _sessions(data.prices["close"], since)
    ]


def _sma_readings(rule: AlertRule, data: InstrumentData, since: date | None) -> list[Reading]:
    up = rule.params["direction"] == "up"
    out = []
    for day, gap in _sessions(data.sma_gap, since):
        if math.isnan(gap):
            out.append(Reading(day, None, "Faltan 200 sesiones para la SMA 200"))
            continue
        side = "arriba" if gap > 0 else "abajo"
        out.append(
            Reading(
                day=day,
                state=gap > 0 if up else gap < 0,
                summary=f"SMA 50 {abs(gap):.1%} {side} de la SMA 200".replace("%", " %"),
                value=gap,
            )
        )
    return out


def _rsi_readings(rule: AlertRule, data: InstrumentData, since: date | None) -> list[Reading]:
    threshold = float(rule.params["threshold"])
    above = rule.params["direction"] == "above"
    out = []
    for day, rsi in _sessions(data.rsi, since):
        if math.isnan(rsi):
            out.append(Reading(day, None, "Historia insuficiente para el RSI"))
            continue
        out.append(
            Reading(
                day=day,
                state=rsi > threshold if above else rsi < threshold,
                summary=f"RSI 14 de {rsi:.1f}",
                value=rsi,
            )
        )
    return out


def _score_readings(rule: AlertRule, data: InstrumentData) -> list[Reading]:
    snap = data.snapshot
    if snap is None:
        return []
    day = date.fromisoformat(snap["as_of"])
    values, na = snap.get("values", {}), snap.get("na", {})
    if rule.params["score"] == "piotroski":
        raw = values.get("piotroski")
        if raw is None:
            reason = na.get("piotroski", "sin dato")
            return [Reading(day, None, f"F-Score N/A: {reason}")]
        score = round(float(raw))
        return [Reading(day, score, f"F-Score de {score}", value=float(score))]
    zone = snap.get("altman_zone")
    z = values.get("altman_z")
    if zone is None or z is None:
        reason = na.get("altman_z", "sin dato")
        return [Reading(day, None, f"Z de Altman N/A: {reason}")]
    return [Reading(day, zone, f"Z de {z:.2f}, {ZONE_LABELS[zone]}", value=float(z))]


def _earnings_readings(rule: AlertRule, data: InstrumentData) -> list[Reading]:
    days = int(rule.params["days"])
    event = data.next_earnings(days)
    if event is None:
        window = "hoy ni mañana" if days == 1 else f"en los próximos {days} días"
        return [Reading(data.today, "", f"Sin reporte {window}")]
    hour = HOURS.get((event.details or {}).get("hour") or "")
    when = f"el {fmt_date(event.date)}" + (f", {hour}" if hour else "")
    return [
        Reading(
            data.today,
            event.date.isoformat(),
            f"Reporta {when}",
            details={"earnings_date": event.date.isoformat(), "hour": hour},
        )
    ]


def readings(rule: AlertRule, data: InstrumentData, since: date | None) -> list[Reading]:
    """Lecturas nuevas de la regla en el instrumento (todas las sesiones desde `since`)."""
    if rule.kind in STOCK_ONLY and data.inst.type == "etf":
        return [Reading(data.today, None, f"No aplica: {NA_ETF}")]
    if rule.kind == "price":
        return _price_readings(rule, data, since)
    if rule.kind == "sma_cross":
        return _sma_readings(rule, data, since)
    if rule.kind == "rsi":
        return _rsi_readings(rule, data, since)
    if rule.kind == "score":
        return _score_readings(rule, data)
    return _earnings_readings(rule, data)


def fires(kind: str, previous: Any, current: Any) -> bool:
    """¿La lectura nueva dispara el aviso? Sin estado previo conocido nunca avisa."""
    if previous is None or current is None:
        return False
    if kind in BOOL_KINDS:
        return previous is False and current is True
    if kind == "earnings":
        return bool(current != "" and current != previous)
    return bool(current != previous)


def message(rule: AlertRule, symbol: str, reading: Reading, previous: Any) -> str:
    """Texto del aviso (bandeja y Telegram)."""
    params = rule.params
    if rule.kind == "price":
        side = "arriba" if params["direction"] == "above" else "abajo"
        level = reading.details["level"]
        text = f"{symbol} cerró en {usd(reading.value or 0.0)}, {side} de {usd(level)}"
        if "level_entered" in reading.details:
            text += f" (el nivel de {usd(reading.details['level_entered'])} ajustado por split)"
        return text
    if rule.kind == "sma_cross":
        if params["direction"] == "up":
            return f"Cruce dorado en {symbol}: la SMA 50 cruzó arriba de la SMA 200"
        return f"Cruce de la muerte en {symbol}: la SMA 50 cruzó abajo de la SMA 200"
    if rule.kind == "rsi":
        side = "arriba" if params["direction"] == "above" else "abajo"
        threshold = _num(float(params["threshold"]))
        return f"RSI 14 de {symbol} en {reading.value or 0.0:.1f}, {side} de {threshold}"
    if rule.kind == "score":
        if params["score"] == "piotroski":
            trend = "mejora" if reading.state > previous else "empeora"
            return f"F-Score de {symbol} pasó de {previous} a {reading.state} ({trend})"
        return (
            f"Z de Altman de {symbol} pasó de {ZONE_LABELS[previous]} a "
            f"{ZONE_LABELS[reading.state]}"
        )
    earnings = date.fromisoformat(reading.state)
    days = (earnings - reading.day).days
    hour = reading.details.get("hour")
    when = "hoy" if days == 0 else "mañana" if days == 1 else f"el {fmt_date(earnings)}"
    suffix = f" ({hour})" if hour else ""
    ahead = f", en {days} días" if days > 1 else ""
    return f"{symbol} reporta resultados {when}{suffix}{ahead}"


# --- Alcance -------------------------------------------------------------------------------


class Scopes:
    """Instrumentos de cada alcance, calculados una vez por revisión."""

    def __init__(self, session: Session) -> None:
        self.session = session

    @cached_property
    def watchlist(self) -> list[Instrument]:
        return watchlist_instruments(self.session)

    @cached_property
    def portfolio(self) -> list[Instrument]:
        return open_instruments(self.session)

    def instruments(self, rule: AlertRule) -> list[Instrument]:
        if rule.scope == "ticker":
            inst = self.session.get(Instrument, rule.instrument_id)
            return [inst] if inst is not None else []
        if rule.scope == "watchlist":
            found = self.watchlist
        elif rule.scope == "portfolio":
            found = self.portfolio
        else:
            found = list({i.id: i for i in [*self.watchlist, *self.portfolio]}.values())
        if rule.kind in STOCK_ONLY:
            found = [i for i in found if i.type != "etf"]
        return sorted(found, key=lambda i: i.symbol)


# --- Revisión ------------------------------------------------------------------------------


@dataclass
class Evaluation:
    created: list[AlertEvent] = field(default_factory=list)
    checked: int = 0  # pares regla × instrumento revisados


def ny_today(now: datetime) -> date:
    return now.astimezone(NEW_YORK).date()


def evaluate(
    session: Session, now: datetime, rules: Sequence[AlertRule] | None = None
) -> Evaluation:
    """Revisa las reglas activas (o `rules`) con los datos guardados y guarda los avisos nuevos.

    No hace commit: el llamador decide (el job o el endpoint).
    """
    if rules is None:
        rules = list(
            session.scalars(select(AlertRule).where(AlertRule.active).order_by(AlertRule.id))
        )
    today = ny_today(now)
    scopes = Scopes(session)
    cache: dict[int, InstrumentData] = {}
    result = Evaluation()
    for rule in rules:
        instruments = scopes.instruments(rule)
        ids = {i.id for i in instruments}
        states = {
            s.instrument_id: s
            for s in session.scalars(select(AlertState).where(AlertState.rule_id == rule.id))
        }
        # Un ticker que salió del alcance pierde su estado: si vuelve, empieza de cero.
        for iid in set(states) - ids:
            session.delete(states.pop(iid))
        for inst in instruments:
            data = cache.setdefault(inst.id, InstrumentData(session, inst, today))
            stored = states.get(inst.id)
            _evaluate_one(session, rule, data, stored, now, result)
            result.checked += 1
    session.flush()
    return result


def _evaluate_one(
    session: Session,
    rule: AlertRule,
    data: InstrumentData,
    stored: AlertState | None,
    now: datetime,
    result: Evaluation,
) -> None:
    since = stored.as_of if stored is not None else None
    new = readings(rule, data, since)
    if not new:
        return
    previous = stored.state if stored is not None else None
    for reading in new:
        if reading.state is None:
            continue  # sin dato: se conserva lo último conocido
        if fires(rule.kind, previous, reading.state):
            event = _store_event(session, rule, data.inst, reading, previous, now)
            if event is not None:
                result.created.append(event)
        previous = reading.state
    last = new[-1]
    if stored is None:
        session.add(
            AlertState(
                rule_id=rule.id,
                instrument_id=data.inst.id,
                as_of=last.day,
                state=previous,
                summary=last.summary,
            )
        )
    else:
        stored.as_of = max(stored.as_of, last.day)
        stored.state = previous
        stored.summary = last.summary
        stored.updated_at = now


def _store_event(
    session: Session,
    rule: AlertRule,
    inst: Instrument,
    reading: Reading,
    previous: Any,
    now: datetime,
) -> AlertEvent | None:
    details: dict[str, Any] = {**reading.details, "value": reading.value}
    if rule.kind == "score":
        details["previous"] = previous
    if rule.note:
        details["note"] = rule.note
    event_id = session.scalar(
        insert(AlertEvent)
        .values(
            rule_id=rule.id,
            instrument_id=inst.id,
            date=reading.day,
            kind=rule.kind,
            message=message(rule, inst.symbol, reading, previous),
            details=details,
            created_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_alert_events_rule_day")
        .returning(AlertEvent.id)
    )
    return session.get(AlertEvent, event_id) if event_id is not None else None


def reset(session: Session, rule: AlertRule) -> None:
    """Borra el estado de la regla: la siguiente revisión fija una línea base nueva."""
    session.execute(delete(AlertState).where(AlertState.rule_id == rule.id))


# --- Envío ---------------------------------------------------------------------------------


def compose(events: Sequence[tuple[AlertEvent, str]], limit: int = MAX_CHARS) -> str:
    """Un solo mensaje con todos los avisos; si no caben, dice cuántos faltan."""
    count = len(events)
    header = f"S15 · {count} alerta{'s' if count != 1 else ''} nueva{'s' if count != 1 else ''}"
    lines = [header, ""]
    for shown, (event, _symbol) in enumerate(events):
        note = event.details.get("note") if event.details else None
        line = f"• {fmt_date(event.date)}: {event.message}" + (f" · {note}" if note else "")
        rest = count - shown
        tail = f"… y {rest} más en la app"
        if len("\n".join([*lines, line])) + len(tail) + 1 > limit:
            lines.append(tail)
            break
        lines.append(line)
    return "\n".join(lines)


@dataclass(frozen=True)
class Delivery:
    status: Literal["sent", "nothing", "not_configured", "failed"]
    sent: int = 0
    error: str | None = None


def pending_events(session: Session, now: datetime) -> list[tuple[AlertEvent, str]]:
    rows = session.execute(
        select(AlertEvent, Instrument.symbol)
        .join(Instrument, Instrument.id == AlertEvent.instrument_id)
        .where(AlertEvent.notified_at.is_(None), AlertEvent.created_at >= now - RESEND_WINDOW)
        .order_by(AlertEvent.date, Instrument.symbol, AlertEvent.id)
    ).all()
    return [(event, symbol) for event, symbol in rows]


def deliver(session: Session, telegram: Telegram | None, now: datetime) -> Delivery:
    """Manda por Telegram los avisos que no se han enviado (de los últimos 3 días)."""
    if telegram is None:
        return Delivery("not_configured")
    pending = pending_events(session, now)
    if not pending:
        return Delivery("nothing")
    try:
        telegram.send(compose(pending))
    except TelegramError as exc:
        logger.warning("no se pudieron enviar las alertas", extra={"error": str(exc)})
        return Delivery("failed", error=str(exc))
    session.execute(
        update(AlertEvent)
        .where(AlertEvent.id.in_([e.id for e, _ in pending]))
        .values(notified_at=now)
    )
    return Delivery("sent", sent=len(pending))


def unread_count(session: Session) -> int:
    query = select(func.count(AlertEvent.id)).where(AlertEvent.read_at.is_(None))
    return int(session.scalar(query) or 0)


# --- Captura ---------------------------------------------------------------------------------


class InvalidRule(ValueError):
    """La regla no tiene sentido (falta un dato o no aplica)."""


class DuplicateRule(ValueError):
    pass


class RuleNotFound(LookupError):
    pass


@dataclass(frozen=True)
class RuleDraft:
    kind: str
    scope: str
    symbol: str | None
    params: dict[str, Any]
    note: str | None


DIRECTIONS = {
    "price": ("above", "below"),
    "sma_cross": ("up", "down"),
    "rsi": ("above", "below"),
}
DEFAULT_DAYS = 7
MAX_DAYS = 60


def clean(
    *,
    kind: str,
    scope: str,
    symbol: str | None,
    direction: str | None = None,
    level: float | None = None,
    threshold: float | None = None,
    score: str | None = None,
    days: int | None = None,
    note: str | None = None,
) -> RuleDraft:
    """Valida la regla y guarda solo los parámetros de su tipo."""
    if (scope == "ticker") != (symbol is not None):
        raise InvalidRule("Indica el ticker solo cuando la alerta es de un ticker")
    if kind == "price" and scope != "ticker":
        raise InvalidRule("Una alerta de precio es de un solo ticker")
    params: dict[str, Any] = {}
    if kind in DIRECTIONS:
        if direction not in DIRECTIONS[kind]:
            raise InvalidRule(f"Dirección inválida para {kind}: usa {' o '.join(DIRECTIONS[kind])}")
        params["direction"] = direction
    if kind == "price":
        if level is None or not level > 0:
            raise InvalidRule("Indica el nivel de precio (mayor que cero)")
        params["level"] = float(level)
    elif kind == "rsi":
        if threshold is None or not 0 < threshold < 100:
            raise InvalidRule("El umbral del RSI va entre 0 y 100 (por ejemplo 70 o 30)")
        params["threshold"] = float(threshold)
    elif kind == "score":
        if score not in SCORE_LABELS:
            raise InvalidRule("Elige el score: piotroski o altman_zone")
        params["score"] = score
    elif kind == "earnings":
        days = DEFAULT_DAYS if days is None else days
        if not 1 <= days <= MAX_DAYS:
            raise InvalidRule(f"La ventana va de 1 a {MAX_DAYS} días")
        params["days"] = int(days)
    clean_note = " ".join((note or "").split()) or None
    return RuleDraft(kind, scope, symbol, params, clean_note)


def _load_ticker(
    session: Session, providers: Providers, draft: RuleDraft, now: datetime
) -> Instrument:
    """Descarga lo que la regla necesita de un ticker nuevo (como al agregarlo a la lista)."""
    assert draft.symbol is not None
    inst = cd.ensure_instrument(session, providers, draft.symbol, now)
    cd.ensure_prices(session, providers, inst, now)  # NoData si no hay ningún precio
    if draft.kind in STOCK_ONLY and inst.type == "etf":
        raise InvalidRule(f"{inst.symbol} es un ETF: no tiene scores ni reportes de resultados")
    if draft.kind == "score":
        cd.ensure_fundamentals(session, providers, inst, now)
        refresh_snapshots(session, [inst])
        session.commit()
    elif draft.kind == "earnings":
        events.refresh(session, providers, inst, now, datasets=(events.CALENDAR,))
        session.commit()
    return inst


def _duplicate(
    session: Session, draft: RuleDraft, instrument_id: int | None, skip: int | None
) -> AlertRule | None:
    query = select(AlertRule).where(
        AlertRule.kind == draft.kind,
        AlertRule.scope == draft.scope,
        AlertRule.params == draft.params,
    )
    query = query.where(
        AlertRule.instrument_id.is_(None)
        if instrument_id is None
        else AlertRule.instrument_id == instrument_id
    )
    if skip is not None:
        query = query.where(AlertRule.id != skip)
    return session.scalars(query.limit(1)).one_or_none()


def get_rule(session: Session, rule_id: int) -> AlertRule:
    rule = session.get(AlertRule, rule_id)
    if rule is None:
        raise RuleNotFound(f"No existe la alerta {rule_id}")
    return rule


def save_rule(
    session: Session,
    providers: Providers,
    draft: RuleDraft,
    now: datetime,
    rule: AlertRule | None = None,
) -> AlertRule:
    """Crea la regla (o reemplaza `rule`) y fija su línea base con los datos de hoy.

    Cambiar la condición borra el estado: la regla vuelve a empezar sin avisar de lo que ya se
    cumple.
    """
    inst = _load_ticker(session, providers, draft, now) if draft.symbol else None
    instrument_id = inst.id if inst else None
    if _duplicate(session, draft, instrument_id, rule.id if rule else None) is not None:
        raise DuplicateRule("Ya tienes esa alerta")
    if rule is None:
        rule = AlertRule()
        session.add(rule)
    rule.kind, rule.scope, rule.instrument_id = draft.kind, draft.scope, instrument_id
    rule.params, rule.note, rule.active = draft.params, draft.note, True
    rule.updated_at = now
    # El nivel de precio se compara con cierres ajustados por los splits que vengan después.
    rule.base_date = last_price_date(session, inst.id) if inst and draft.kind == "price" else None
    session.flush()
    reset(session, rule)
    evaluate(session, now, [rule])
    session.commit()
    return rule


def set_active(session: Session, rule: AlertRule, active: bool, now: datetime) -> None:
    """Pausa o reanuda. Al reanudar empieza de cero: no avisa de lo que pasó en la pausa."""
    if rule.active == active:
        return
    rule.active, rule.updated_at = active, now
    reset(session, rule)
    if active:
        session.flush()
        evaluate(session, now, [rule])
    session.commit()
