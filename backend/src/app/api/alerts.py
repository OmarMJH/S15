"""Alertas: reglas, bandeja de avisos y prueba de Telegram (PLAN.md 1.15, entregable 3.2)."""

from collections import defaultdict
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import NowDep, ProvidersDep, SessionDep, SettingsDep
from app.api.schemas import (
    AlertEventOut,
    AlertEventsOut,
    AlertReadIn,
    AlertRuleIn,
    AlertRuleOut,
    AlertRulePatch,
    AlertRulesOut,
    AlertStateOut,
    TelegramStatusOut,
    TelegramTestOut,
    UnreadOut,
)
from app.db.models import AlertEvent, AlertRule, AlertState, Instrument
from app.services import alerts, telegram
from app.services import company_data as cd
from app.services.telegram import TelegramError

router = APIRouter(prefix="/alerts", tags=["alertas"])

EVENTS_LIMIT = 500


def _met(kind: str, state: Any) -> bool | None:
    if state is None or kind == "score":
        return None
    if kind == "earnings":
        return bool(state != "")
    return bool(state)


def _rule_out(
    session: Session,
    rule: AlertRule,
    states: list[tuple[AlertState, str]],
    counts: dict[int | None, tuple[int, Any]],
) -> AlertRuleOut:
    inst = session.get(Instrument, rule.instrument_id) if rule.instrument_id else None
    params = rule.params
    out_states = [
        AlertStateOut(
            ticker=symbol,
            as_of=state.as_of,
            met=_met(rule.kind, state.state),
            summary=state.summary,
        )
        for state, symbol in states
    ]
    # Los que cumplen primero; después, por ticker.
    out_states.sort(key=lambda s: (s.met is not True, s.ticker))
    count, last = counts.get(rule.id, (0, None))
    return AlertRuleOut(
        id=rule.id,
        kind=rule.kind,
        scope=rule.scope,
        ticker=inst.symbol if inst else None,
        name=inst.name if inst else None,
        direction=params.get("direction"),
        level=params.get("level"),
        level_adjusted=alerts.adjusted_level(session, rule),
        threshold=params.get("threshold"),
        score=params.get("score"),
        days=params.get("days"),
        active=rule.active,
        note=rule.note,
        description=alerts.describe(rule.kind, params),
        scope_label=inst.symbol if inst else alerts.SCOPE_LABELS[rule.scope],
        created_at=rule.created_at,
        events=count,
        last_event=last,
        states=out_states,
    )


def _rules(session: Session, only: AlertRule | None = None) -> list[AlertRuleOut]:
    query = select(AlertRule).order_by(AlertRule.created_at.desc(), AlertRule.id.desc())
    rules = [only] if only is not None else list(session.scalars(query))
    ids = [r.id for r in rules]
    states: dict[int, list[tuple[AlertState, str]]] = defaultdict(list)
    for state, symbol in session.execute(
        select(AlertState, Instrument.symbol)
        .join(Instrument, Instrument.id == AlertState.instrument_id)
        .where(AlertState.rule_id.in_(ids))
    ):
        states[state.rule_id].append((state, symbol))
    counts = {
        rule_id: (int(n), last)
        for rule_id, n, last in session.execute(
            select(AlertEvent.rule_id, func.count(), func.max(AlertEvent.date))
            .where(AlertEvent.rule_id.in_(ids))
            .group_by(AlertEvent.rule_id)
        )
    }
    return [_rule_out(session, r, states[r.id], counts) for r in rules]


def _draft(body: AlertRuleIn) -> alerts.RuleDraft:
    try:
        symbol = cd.normalize_symbol(body.ticker) if body.ticker else None
        return alerts.clean(
            kind=body.kind,
            scope=body.scope,
            symbol=symbol,
            direction=body.direction,
            level=body.level,
            threshold=body.threshold,
            score=body.score,
            days=body.days,
            note=body.note,
        )
    except (cd.InvalidSymbol, alerts.InvalidRule) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _save(
    session: Session,
    providers: ProvidersDep,
    draft: alerts.RuleDraft,
    now: NowDep,
    rule: AlertRule | None = None,
) -> AlertRuleOut:
    try:
        saved = alerts.save_rule(session, providers, draft, now, rule)
    except cd.NoData as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except alerts.InvalidRule as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except alerts.DuplicateRule as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _rules(session, saved)[0]


def _get(session: Session, rule_id: int) -> AlertRule:
    try:
        return alerts.get_rule(session, rule_id)
    except alerts.RuleNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/rules", response_model=AlertRulesOut, summary="Reglas con lo último que vieron")
def list_rules(session: SessionDep, settings: SettingsDep) -> AlertRulesOut:
    return AlertRulesOut(
        rules=_rules(session),
        telegram=TelegramStatusOut(configured=telegram.from_settings(settings) is not None),
    )


@router.post(
    "/rules",
    response_model=AlertRuleOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crea una alerta y fija su línea base (no avisa de lo que ya se cumple)",
)
def create_rule(
    body: AlertRuleIn, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> AlertRuleOut:
    return _save(session, providers, _draft(body), now)


@router.put(
    "/rules/{rule_id}",
    response_model=AlertRuleOut,
    summary="Cambia la condición (empieza de cero)",
)
def replace_rule(
    rule_id: int, body: AlertRuleIn, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> AlertRuleOut:
    rule = _get(session, rule_id)
    return _save(session, providers, _draft(body), now, rule)


@router.patch("/rules/{rule_id}", response_model=AlertRuleOut, summary="Pausa, reanuda o nota")
def patch_rule(
    rule_id: int, body: AlertRulePatch, session: SessionDep, now: NowDep
) -> AlertRuleOut:
    rule = _get(session, rule_id)
    if "note" in body.model_fields_set:
        rule.note = " ".join((body.note or "").split()) or None
        rule.updated_at = now
        session.commit()
    if body.active is not None:
        alerts.set_active(session, rule, body.active, now)
    return _rules(session, rule)[0]


@router.delete(
    "/rules/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borra la regla (sus avisos se conservan)",
)
def delete_rule(rule_id: int, session: SessionDep) -> None:
    session.delete(_get(session, rule_id))
    session.commit()


@router.get("/events", response_model=AlertEventsOut, summary="Bandeja de avisos")
def list_events(
    session: SessionDep,
    limit: int = Query(100, ge=1, le=EVENTS_LIMIT),
    unread_only: bool = False,
) -> AlertEventsOut:
    query = select(AlertEvent, Instrument.symbol).join(
        Instrument, Instrument.id == AlertEvent.instrument_id
    )
    if unread_only:
        query = query.where(AlertEvent.read_at.is_(None))
    rows = session.execute(
        query.order_by(
            AlertEvent.date.desc(), AlertEvent.created_at.desc(), AlertEvent.id.desc()
        ).limit(limit)
    ).all()
    total = int(session.scalar(select(func.count(AlertEvent.id))) or 0)
    return AlertEventsOut(
        unread=alerts.unread_count(session),
        total=total,
        items=[
            AlertEventOut(
                id=event.id,
                rule_id=event.rule_id,
                ticker=symbol,
                date=event.date,
                kind=event.kind,
                message=event.message,
                note=(event.details or {}).get("note"),
                created_at=event.created_at,
                read=event.read_at is not None,
                notified=event.notified_at is not None,
            )
            for event, symbol in rows
        ],
    )


@router.post("/events/read", response_model=UnreadOut, summary="Marca avisos como leídos")
def mark_read(body: AlertReadIn, session: SessionDep, now: NowDep) -> UnreadOut:
    query = update(AlertEvent).where(AlertEvent.read_at.is_(None)).values(read_at=now)
    if body.ids is not None:
        query = query.where(AlertEvent.id.in_(body.ids))
    session.execute(query)
    session.commit()
    return UnreadOut(unread=alerts.unread_count(session))


@router.get("/unread", response_model=UnreadOut, summary="Avisos sin leer (para el menú)")
def unread(session: SessionDep) -> UnreadOut:
    return UnreadOut(unread=alerts.unread_count(session))


@router.post(
    "/telegram/test",
    response_model=TelegramTestOut,
    summary="Manda un mensaje de prueba por Telegram",
)
def test_telegram(settings: SettingsDep) -> TelegramTestOut:
    client = telegram.from_settings(settings)
    if client is None:
        return TelegramTestOut(
            ok=False, error="Falta TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID en .env"
        )
    try:
        client.send("S15: prueba de notificación. Las alertas llegarán aquí.")
    except TelegramError as exc:
        return TelegramTestOut(ok=False, error=str(exc))
    return TelegramTestOut(ok=True, error=None)
