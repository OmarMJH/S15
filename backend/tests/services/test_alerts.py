"""Alertas: disparo por flanco, sesiones perdidas, splits, scores, reportes y Telegram (3.2)."""

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx2
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.analytics import technical
from app.db.models import (
    AlertEvent,
    AlertRule,
    AlertState,
    CalendarEvent,
    CorporateAction,
    Instrument,
    MetricsSnapshot,
    PriceDaily,
    WatchlistItem,
)
from app.db.upsert import upsert
from app.services import alerts
from app.services.alerts import InvalidRule, clean, compose, deliver, evaluate, fires
from app.services.telegram import Telegram, TelegramError

# Viernes 7-mar-2025, 18:00 en Nueva York.
NOW = datetime(2025, 3, 7, 23, 0, tzinfo=UTC)
TODAY = date(2025, 3, 7)
TOKEN = "123456:SECRETO"


# --- Sin base de datos -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "previous", "current", "expected"),
    [
        ("price", False, True, True),
        ("price", True, True, False),  # sigue cumpliéndose: no se repite
        ("price", True, False, False),  # deja de cumplirse: se rearma sin avisar
        ("price", None, True, False),  # línea base
        ("rsi", False, None, False),  # sin dato
        ("score", 6, 8, True),
        ("score", 8, 8, False),
        ("score", "gris", "peligro", True),
        ("earnings", "", "2025-03-12", True),
        ("earnings", "2025-03-12", "2025-03-12", False),
        ("earnings", "2025-03-12", "2025-03-13", True),  # se movió
        ("earnings", "2025-03-12", "", False),  # ya pasó
    ],
)
def test_dispara_por_flanco(kind: str, previous: Any, current: Any, expected: bool) -> None:
    assert fires(kind, previous, current) is expected


@pytest.mark.parametrize(
    ("kind", "params", "text"),
    [
        ("price", {"direction": "below", "level": 1250.5}, "Cierra abajo de $1,250.50"),
        (
            "sma_cross",
            {"direction": "down"},
            "Cruce de la muerte: la SMA 50 cruza abajo de la SMA 200",
        ),
        ("rsi", {"direction": "above", "threshold": 70.0}, "RSI 14 arriba de 70"),
        ("score", {"score": "piotroski"}, "Cambia el F-Score de Piotroski"),
        ("score", {"score": "altman_zone"}, "Cambia la zona Z de Altman"),
        ("earnings", {"days": 1}, "Reporte de resultados hoy o mañana"),
        ("earnings", {"days": 14}, "Reporte de resultados en los próximos 14 días"),
    ],
)
def test_describe_la_condicion(kind: str, params: dict[str, Any], text: str) -> None:
    assert alerts.describe(kind, params) == text


def test_valida_la_regla() -> None:
    draft = clean(kind="rsi", scope="watchlist", symbol=None, direction="below", threshold=30)
    assert draft.params == {"direction": "below", "threshold": 30.0}

    earnings = clean(kind="earnings", scope="tracked", symbol=None, level=5, note="  ver  guía ")
    assert earnings.params == {"days": 7}  # solo los parámetros de su tipo
    assert earnings.note == "ver guía"

    for kwargs, error in [
        ({"kind": "price", "scope": "watchlist", "direction": "above", "level": 1}, "un solo"),
        ({"kind": "price", "scope": "ticker", "symbol": "A", "direction": "up", "level": 1}, "Dir"),
        ({"kind": "price", "scope": "ticker", "symbol": "A", "direction": "above"}, "nivel"),
        (
            {"kind": "rsi", "scope": "ticker", "symbol": "A", "direction": "above", "threshold": 0},
            "0",
        ),
        ({"kind": "rsi", "scope": "ticker", "direction": "above", "threshold": 70}, "ticker"),
        ({"kind": "score", "scope": "watchlist", "score": "beneish"}, "score"),
        ({"kind": "earnings", "scope": "watchlist", "days": 61}, "60"),
    ]:
        with pytest.raises(InvalidRule, match=error):
            clean(**{"symbol": None, **kwargs})


def _event(day: date, message: str, note: str | None = None) -> tuple[AlertEvent, str]:
    details = {"note": note} if note else {}
    return AlertEvent(date=day, message=message, details=details), "AAA"


def test_un_solo_mensaje_y_si_no_cabe_dice_cuantos_faltan() -> None:
    events = [_event(date(2025, 3, d), f"Aviso {d}") for d in (3, 4)]
    events.append(_event(date(2025, 3, 5), "Aviso 5", note="tomar ganancias"))

    assert compose(events) == (
        "S15 · 3 alertas nuevas\n\n"
        "• 3 mar 2025: Aviso 3\n"
        "• 4 mar 2025: Aviso 4\n"
        "• 5 mar 2025: Aviso 5 · tomar ganancias"
    )
    short = compose(events, limit=70)
    assert short.endswith("• 3 mar 2025: Aviso 3\n… y 2 más en la app")
    assert len(short) <= 70


def _telegram(handler: Any) -> Telegram:
    return Telegram(TOKEN, "42", client=httpx2.Client(transport=httpx2.MockTransport(handler)))


def test_telegram_manda_texto_plano_al_chat() -> None:
    sent: list[httpx2.Request] = []

    def ok(request: httpx2.Request) -> httpx2.Response:
        sent.append(request)
        return httpx2.Response(200, json={"ok": True})

    _telegram(ok).send("hola")

    assert sent[0].url.path == f"/bot{TOKEN}/sendMessage"
    assert json.loads(sent[0].content) == {
        "chat_id": "42",
        "text": "hola",
        "disable_web_page_preview": True,
    }


def test_los_errores_de_telegram_no_muestran_el_token() -> None:
    def rejected(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(401, json={"ok": False, "description": f"Unauthorized {TOKEN}"})

    def offline(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(f"no se pudo abrir {request.url}")

    with pytest.raises(TelegramError) as rejected_exc:
        _telegram(rejected).send("x")
    assert str(rejected_exc.value) == "Telegram respondió 401: Unauthorized ***"

    with pytest.raises(TelegramError) as offline_exc:
        _telegram(offline).send("x")
    assert str(offline_exc.value) == "falla de red (ConnectError)"
    assert offline_exc.value.__cause__ is None
    assert offline_exc.value.__suppress_context__


# --- Con base de datos -------------------------------------------------------------------

db = pytest.mark.db


def instrument(session: Session, symbol: str = "AAA", kind: str = "stock") -> Instrument:
    upsert(session, Instrument, [{"symbol": symbol, "type": kind, "name": f"{symbol} Inc"}])
    return session.scalars(select(Instrument).where(Instrument.symbol == symbol)).one()


def add_prices(
    session: Session, inst: Instrument, closes: Sequence[float], start: date
) -> list[date]:
    days = [ts.date() for ts in pd.bdate_range(start, periods=len(closes))]
    upsert(
        session,
        PriceDaily,
        [
            {
                "instrument_id": inst.id,
                "date": day,
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "adj_close": close,
                "volume": 1000,
                "source": "prueba",
            }
            for day, close in zip(days, closes, strict=True)
        ],
    )
    return days


def next_day(day: date) -> date:
    return (pd.Timestamp(day) + pd.offsets.BDay()).date()


def rule(
    session: Session,
    kind: str,
    params: dict[str, Any],
    inst: Instrument | None = None,
    scope: str | None = None,
    base_date: date | None = None,
    note: str | None = None,
) -> AlertRule:
    row = AlertRule(
        kind=kind,
        scope=scope or ("ticker" if inst else "watchlist"),
        instrument_id=inst.id if inst else None,
        params=params,
        base_date=base_date,
        note=note,
        active=True,
    )
    session.add(row)
    session.flush()
    return row


def state(session: Session, r: AlertRule, inst: Instrument) -> AlertState | None:
    return session.get(AlertState, (r.id, inst.id))


@db
def test_precio_avisa_al_cruzar_revisa_los_dias_perdidos_y_se_rearma(db_session: Session) -> None:
    inst = instrument(db_session)
    days = add_prices(db_session, inst, [100, 101, 102], date(2025, 3, 3))
    r = rule(db_session, "price", {"direction": "above", "level": 105.0}, inst, note="vender")

    assert evaluate(db_session, NOW).created == []  # línea base: hoy no se cumple
    base = state(db_session, r, inst)
    assert base is not None
    assert (base.as_of, base.state, base.summary) == (
        days[-1],
        False,
        "Cierre de $102.00 el 5 mar 2025",
    )

    # WSL cerrado cuatro sesiones: cruza, regresa, vuelve a cruzar y se queda arriba.
    more = add_prices(db_session, inst, [106, 104, 107, 108], next_day(days[-1]))
    created = evaluate(db_session, NOW + timedelta(days=4)).created

    assert [e.date for e in created] == [more[0], more[2]]
    assert created[0].message == "AAA cerró en $106.00, arriba de $105.00"
    assert created[0].details == {"level": 105.0, "value": 106.0, "note": "vender"}
    assert evaluate(db_session, NOW + timedelta(days=4)).created == []  # sin sesiones nuevas
    after = state(db_session, r, inst)
    assert after is not None
    assert (after.as_of, after.state) == (more[-1], True)


@db
def test_un_nivel_ya_cumplido_al_crear_no_avisa(db_session: Session) -> None:
    inst = instrument(db_session)
    days = add_prices(db_session, inst, [110, 112], date(2025, 3, 3))
    rule(db_session, "price", {"direction": "above", "level": 105.0}, inst)

    assert evaluate(db_session, NOW).created == []
    add_prices(db_session, inst, [113], next_day(days[-1]))
    assert evaluate(db_session, NOW).created == []  # sigue arriba: no hubo cruce


@db
def test_el_nivel_se_ajusta_por_los_splits_posteriores(db_session: Session) -> None:
    inst = instrument(db_session)
    days = add_prices(db_session, inst, [240, 244], date(2025, 3, 3))
    above = rule(
        db_session, "price", {"direction": "above", "level": 250.0}, inst, base_date=days[1]
    )
    below = rule(
        db_session, "price", {"direction": "below", "level": 200.0}, inst, base_date=days[1]
    )
    assert evaluate(db_session, NOW).created == []

    # Split 4:1: el proveedor reexpresa la historia y el cierre baja a la cuarta parte.
    split_day = next_day(days[1])
    add_prices(db_session, inst, [60, 61, 63], days[0])
    upsert(
        db_session,
        CorporateAction,
        [
            {
                "instrument_id": inst.id,
                "date": split_day,
                "type": "split",
                "value": 4.0,
                "source": "prueba",
            }
        ],
    )
    created = evaluate(db_session, NOW).created

    assert [(e.rule_id, e.message) for e in created] == [
        (above.id, "AAA cerró en $63.00, arriba de $62.50 (el nivel de $250.00 ajustado por split)")
    ]
    assert alerts.adjusted_level(db_session, above) == 62.5
    assert alerts.adjusted_level(db_session, below) == 50.0  # 63 > 50: no es una caída


@db
def test_cruce_dorado_en_la_sesion_exacta(db_session: Session) -> None:
    inst = instrument(db_session)
    closes = [*np.linspace(200, 100, 230), *np.linspace(101, 220, 70)]
    days = add_prices(db_session, inst, closes[:250], date(2024, 1, 1))
    rule(db_session, "sma_cross", {"direction": "up"}, inst)
    assert evaluate(db_session, NOW).created == []

    add_prices(db_session, inst, closes[250:], next_day(days[-1]))
    created = evaluate(db_session, NOW).created

    series = pd.Series(closes)
    above = series.rolling(50).mean() > series.rolling(200).mean()
    first = int(np.argmax(above.to_numpy() & ~above.shift(1, fill_value=True).to_numpy()))
    assert first >= 250
    all_days = [ts.date() for ts in pd.bdate_range(date(2024, 1, 1), periods=len(closes))]
    assert [e.date for e in created] == [all_days[first]]
    assert created[0].message == "Cruce dorado en AAA: la SMA 50 cruzó arriba de la SMA 200"


@db
def test_rsi_abajo_del_umbral(db_session: Session) -> None:
    inst = instrument(db_session)
    closes = [100 + (i % 2) for i in range(30)] + [100 - 2 * i for i in range(1, 11)]
    days = add_prices(db_session, inst, closes[:30], date(2025, 1, 6))
    rule(db_session, "rsi", {"direction": "below", "threshold": 30.0}, inst)
    assert evaluate(db_session, NOW).created == []

    add_prices(db_session, inst, closes[30:], next_day(days[-1]))
    created = evaluate(db_session, NOW).created

    rsi = technical.rsi(pd.Series(closes, dtype="float64"))
    first = int(np.argmax((rsi < 30).to_numpy()))
    all_days = [ts.date() for ts in pd.bdate_range(date(2025, 1, 6), periods=len(closes))]
    assert [e.date for e in created] == [all_days[first]]
    assert created[0].message == f"RSI 14 de AAA en {rsi.iloc[first]:.1f}, abajo de 30"


def snapshot(
    session: Session, inst: Instrument, day: date, f_score: float | None, zone: str | None
) -> None:
    upsert(
        session,
        MetricsSnapshot,
        [
            {
                "instrument_id": inst.id,
                "as_of": day,
                "metrics": {
                    "as_of": day.isoformat(),
                    "values": {"piotroski": f_score, "altman_z": 2.5 if zone else None},
                    "na": {} if f_score is not None else {"piotroski": "faltan datos"},
                    "altman_zone": zone,
                },
            }
        ],
    )


@db
def test_cambio_de_score(db_session: Session) -> None:
    inst = instrument(db_session)
    db_session.add(WatchlistItem(instrument_id=inst.id))
    f_score = rule(db_session, "score", {"score": "piotroski"})
    zone = rule(db_session, "score", {"score": "altman_zone"})
    snapshot(db_session, inst, date(2025, 3, 3), 6, "gris")
    assert evaluate(db_session, NOW).created == []

    snapshot(db_session, inst, date(2025, 3, 4), 8, "peligro")
    created = evaluate(db_session, NOW).created
    assert [(e.rule_id, e.message) for e in created] == [
        (f_score.id, "F-Score de AAA pasó de 6 a 8 (mejora)"),
        (zone.id, "Z de Altman de AAA pasó de zona gris a zona de peligro"),
    ]
    assert created[0].details["previous"] == 6

    snapshot(db_session, inst, date(2025, 3, 5), None, "peligro")  # N/A: se conserva el 8
    assert evaluate(db_session, NOW).created == []
    kept = state(db_session, f_score, inst)
    assert kept is not None
    assert kept.state == 8
    assert kept.summary == "F-Score N/A: faltan datos"
    snapshot(db_session, inst, date(2025, 3, 6), 8, "peligro")
    assert evaluate(db_session, NOW).created == []


def earnings_on(session: Session, inst: Instrument, day: date, hour: str = "amc") -> None:
    session.execute(delete(CalendarEvent).where(CalendarEvent.instrument_id == inst.id))
    upsert(
        session,
        CalendarEvent,
        [
            {
                "instrument_id": inst.id,
                "date": day,
                "type": "earnings",
                "details": {"hour": hour},
                "source": "prueba",
            }
        ],
    )


@db
def test_reporte_que_entra_a_la_ventana_y_se_mueve(db_session: Session) -> None:
    inst = instrument(db_session)
    etf = instrument(db_session, "SPY", kind="etf")
    db_session.add_all([WatchlistItem(instrument_id=inst.id), WatchlistItem(instrument_id=etf.id)])
    r = rule(db_session, "earnings", {"days": 7})
    earnings_on(db_session, inst, date(2025, 3, 20))  # fuera de la ventana
    assert evaluate(db_session, NOW).created == []
    assert state(db_session, r, etf) is None  # los ETF no reportan

    earnings_on(db_session, inst, date(2025, 3, 12))
    created = evaluate(db_session, NOW).created
    assert [(e.date, e.message) for e in created] == [
        (TODAY, "AAA reporta resultados el 12 mar 2025 (después del cierre), en 5 días")
    ]
    assert evaluate(db_session, NOW).created == []

    tomorrow = NOW + timedelta(days=1)
    earnings_on(db_session, inst, date(2025, 3, 9), hour="bmo")  # la adelantaron
    (moved,) = evaluate(db_session, tomorrow).created
    assert moved.message == "AAA reporta resultados mañana (antes de la apertura)"


@db
def test_alcance_de_la_lista(db_session: Session) -> None:
    a, b = instrument(db_session, "AAA"), instrument(db_session, "BBB")
    rising = [100 + i for i in range(40)]
    add_prices(db_session, a, rising, date(2025, 1, 6))
    add_prices(db_session, b, rising, date(2025, 1, 6))
    db_session.add(WatchlistItem(instrument_id=a.id))
    r = rule(db_session, "rsi", {"direction": "above", "threshold": 70.0})
    assert evaluate(db_session, NOW).created == []

    # B entra a la lista ya arriba de 70: solo línea base, no aviso.
    db_session.add(WatchlistItem(instrument_id=b.id))
    db_session.flush()
    assert evaluate(db_session, NOW).created == []
    b_state = state(db_session, r, b)
    assert b_state is not None
    assert b_state.state is True

    # A sale de la lista: pierde su estado (si vuelve, empieza de cero).
    db_session.execute(delete(WatchlistItem).where(WatchlistItem.instrument_id == a.id))
    evaluate(db_session, NOW)
    assert state(db_session, r, a) is None


@db
def test_reglas_en_pausa_no_se_revisan(db_session: Session) -> None:
    inst = instrument(db_session)
    add_prices(db_session, inst, [100], date(2025, 3, 3))
    r = rule(db_session, "price", {"direction": "above", "level": 105.0}, inst)
    r.active = False
    db_session.flush()

    assert evaluate(db_session, NOW).checked == 0
    assert state(db_session, r, inst) is None


def _stored_event(session: Session, inst: Instrument, day: date, created: datetime) -> AlertEvent:
    r = rule(session, "price", {"direction": "above", "level": 1.0}, inst)
    event = AlertEvent(
        rule_id=r.id,
        instrument_id=inst.id,
        date=day,
        kind="price",
        message=f"Aviso del {day.isoformat()}",
        details={},
        created_at=created,
    )
    session.add(event)
    session.flush()
    return event


@db
def test_envio_por_telegram(db_session: Session) -> None:
    inst = instrument(db_session)
    old = _stored_event(db_session, inst, date(2025, 2, 27), NOW - timedelta(days=5))
    new = _stored_event(db_session, inst, date(2025, 3, 6), NOW - timedelta(hours=1))
    texts: list[str] = []
    fail = {"on": True}

    def handler(request: httpx2.Request) -> httpx2.Response:
        if fail["on"]:
            return httpx2.Response(400, json={"ok": False, "description": "chat not found"})
        texts.append(json.loads(request.content)["text"])
        return httpx2.Response(200, json={"ok": True})

    assert deliver(db_session, None, NOW).status == "not_configured"

    failed = deliver(db_session, _telegram(handler), NOW)
    assert (failed.status, failed.error) == ("failed", "Telegram respondió 400: chat not found")
    assert new.notified_at is None  # se reintenta en la siguiente revisión

    fail["on"] = False
    sent = deliver(db_session, _telegram(handler), NOW)
    assert (sent.status, sent.sent) == ("sent", 1)  # el viejo ya no se manda
    assert texts == ["S15 · 1 alerta nueva\n\n• 6 mar 2025: Aviso del 2025-03-06"]
    db_session.refresh(new)
    db_session.refresh(old)
    assert new.notified_at == NOW
    assert old.notified_at is None
    assert deliver(db_session, _telegram(handler), NOW).status == "nothing"


@db
def test_contador_de_no_leidos(db_session: Session) -> None:
    inst = instrument(db_session)
    first = _stored_event(db_session, inst, date(2025, 3, 5), NOW)
    _stored_event(db_session, inst, date(2025, 3, 6), NOW)
    assert alerts.unread_count(db_session) == 2

    db_session.execute(update(AlertEvent).where(AlertEvent.id == first.id).values(read_at=NOW))
    assert alerts.unread_count(db_session) == 1
