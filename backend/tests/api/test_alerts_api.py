"""API de alertas: reglas, línea base, pausa, bandeja y prueba de Telegram (3.2)."""

from datetime import date
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import AlertEvent, AlertRule, AlertState, Instrument, PriceDaily
from app.services import telegram
from app.services.portfolio import tracked_instruments
from app.services.telegram import Telegram
from tests.api.conftest import NOW

pytestmark = pytest.mark.db


def last_close(session: Session, symbol: str) -> float:
    return session.scalars(
        select(PriceDaily.close)
        .join(Instrument, Instrument.id == PriceDaily.instrument_id)
        .where(Instrument.symbol == symbol)
        .order_by(PriceDaily.date.desc())
        .limit(1)
    ).one()


def create(client: TestClient, **body: Any) -> dict[str, Any]:
    res = client.post("/api/alerts/rules", json=body)
    assert res.status_code == 201, res.text
    return dict(res.json())


def settings(client: TestClient, **values: Any) -> None:
    """Sustituye la configuración de la API (sin depender del .env de quien corre la prueba)."""
    cfg = get_settings().model_copy(update=values)
    client.app.dependency_overrides[get_settings] = lambda: cfg


def test_alerta_de_precio_fija_su_linea_base(client: TestClient, db_session: Session) -> None:
    rule = create(
        client, kind="price", scope="ticker", ticker="demo", direction="above", level=1000
    )

    close = last_close(db_session, "DEMO")
    assert rule["ticker"] == "DEMO"
    assert rule["description"] == "Cierra arriba de $1,000.00"
    assert rule["scope_label"] == "DEMO"
    assert (rule["level"], rule["level_adjusted"], rule["events"]) == (1000.0, None, 0)
    assert rule["states"] == [
        {
            "ticker": "DEMO",
            "as_of": "2025-03-03",
            "met": False,
            "summary": f"Cierre de ${close:,.2f} el 3 mar 2025",
        }
    ]
    stored = db_session.get(AlertRule, rule["id"])
    assert stored is not None
    assert stored.base_date == date(2025, 3, 3)
    # Con una alerta propia, DEMO entra a los jobs aunque no esté en la lista.
    assert [i.symbol for i in tracked_instruments(db_session)] == ["DEMO"]

    again = client.post(
        "/api/alerts/rules",
        json={
            "kind": "price",
            "scope": "ticker",
            "ticker": "DEMO",
            "direction": "above",
            "level": 1000,
        },
    )
    assert again.status_code == 409


@pytest.mark.parametrize(
    ("body", "status", "detail"),
    [
        (
            {"kind": "price", "scope": "watchlist", "direction": "above", "level": 10},
            422,
            "Una alerta de precio es de un solo ticker",
        ),
        ({"kind": "rsi", "scope": "ticker", "ticker": "$$", "direction": "above"}, 422, "inválido"),
        ({"kind": "score", "scope": "ticker", "ticker": "SPY", "score": "piotroski"}, 422, "ETF"),
        (
            {
                "kind": "price",
                "scope": "ticker",
                "ticker": "NOEXISTE",
                "direction": "above",
                "level": 1,
            },
            404,
            "NOEXISTE",
        ),
    ],
)
def test_rechaza_reglas_invalidas(
    client: TestClient, body: dict[str, Any], status: int, detail: str
) -> None:
    res = client.post("/api/alerts/rules", json=body)
    assert res.status_code == status
    assert detail in res.json()["detail"]


def test_regla_de_la_lista_pausa_y_cambio(client: TestClient, db_session: Session) -> None:
    assert client.post("/api/watchlist", json={"ticker": "DEMO"}).status_code == 201
    rule = create(client, kind="rsi", scope="watchlist", direction="below", threshold=30)
    assert rule["scope_label"] == "Lista de interés"
    assert rule["description"] == "RSI 14 abajo de 30"
    assert [s["ticker"] for s in rule["states"]] == ["DEMO"]

    paused = client.patch(f"/api/alerts/rules/{rule['id']}", json={"active": False}).json()
    assert (paused["active"], paused["states"]) == (False, [])
    resumed = client.patch(
        f"/api/alerts/rules/{rule['id']}", json={"active": True, "note": "  revisar  "}
    ).json()
    assert resumed["active"] is True
    assert resumed["note"] == "revisar"
    assert [s["ticker"] for s in resumed["states"]] == ["DEMO"]

    changed = client.put(
        f"/api/alerts/rules/{rule['id']}",
        json={"kind": "earnings", "scope": "watchlist", "days": 30},
    ).json()
    assert changed["description"] == "Reporte de resultados en los próximos 30 días"
    # El calendario falso de DEMO tiene un reporte el 30-abr: fuera de 30 días desde el 3-mar.
    assert changed["states"][0]["summary"] == "Sin reporte en los próximos 30 días"
    assert changed["states"][0]["met"] is False

    listing = client.get("/api/alerts/rules").json()
    assert [r["id"] for r in listing["rules"]] == [rule["id"]]


def test_bandeja_de_avisos(client: TestClient, db_session: Session) -> None:
    rule = create(client, kind="price", scope="ticker", ticker="DEMO", direction="below", level=1)
    inst_id = db_session.scalars(select(Instrument.id).where(Instrument.symbol == "DEMO")).one()
    for day in (date(2025, 2, 27), date(2025, 2, 28)):
        db_session.add(
            AlertEvent(
                rule_id=rule["id"],
                instrument_id=inst_id,
                date=day,
                kind="price",
                message=f"Aviso del {day.isoformat()}",
                details={"note": "nota"},
                created_at=NOW,
            )
        )
    db_session.flush()

    inbox = client.get("/api/alerts/events").json()
    assert (inbox["unread"], inbox["total"]) == (2, 2)
    assert [e["date"] for e in inbox["items"]] == ["2025-02-28", "2025-02-27"]
    assert inbox["items"][0]["note"] == "nota"
    assert client.get("/api/alerts/unread").json() == {"unread": 2}

    first = inbox["items"][0]["id"]
    assert client.post("/api/alerts/events/read", json={"ids": [first]}).json() == {"unread": 1}
    unread = client.get("/api/alerts/events", params={"unread_only": True}).json()
    assert [e["date"] for e in unread["items"]] == ["2025-02-27"]
    assert client.post("/api/alerts/events/read", json={}).json() == {"unread": 0}

    listing = client.get("/api/alerts/rules").json()["rules"][0]
    assert (listing["events"], listing["last_event"]) == (2, "2025-02-28")

    # Al borrar la regla, los avisos se quedan (sin regla) y su estado se va.
    assert client.delete(f"/api/alerts/rules/{rule['id']}").status_code == 204
    kept = client.get("/api/alerts/events").json()["items"]
    assert [e["rule_id"] for e in kept] == [None, None]
    assert db_session.scalars(select(AlertState)).all() == []
    assert client.delete(f"/api/alerts/rules/{rule['id']}").status_code == 404


def test_prueba_de_telegram(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    settings(client, telegram_bot_token=None, telegram_chat_id=None)
    assert client.get("/api/alerts/rules").json()["telegram"] == {"configured": False}
    missing = client.post("/api/alerts/telegram/test").json()
    assert missing == {"ok": False, "error": "Falta TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID en .env"}

    texts: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        texts.append(request.content.decode())
        return httpx2.Response(200, json={"ok": True})

    def fake(cfg: Settings, client: Any = None) -> Telegram | None:
        transport = httpx2.MockTransport(handler)
        return Telegram("1:x", "42", client=httpx2.Client(transport=transport))

    monkeypatch.setattr(telegram, "from_settings", fake)
    assert client.get("/api/alerts/rules").json()["telegram"] == {"configured": True}
    assert client.post("/api/alerts/telegram/test").json() == {"ok": True, "error": None}
    assert "prueba de notificación" in texts[0]
