"""Análisis del portafolio: rendimiento, asignación, riesgo, correlaciones y dividendos."""

from datetime import date
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import (
    CalendarEvent,
    CorporateAction,
    Instrument,
    MacroObservation,
    MacroSeries,
    PriceDaily,
)
from tests.api.conftest import NOW
from tests.api.test_portfolio_api import close_on, post, trade

pytestmark = pytest.mark.db


def analysis(client: TestClient) -> dict[str, Any]:
    res = client.get("/api/portfolio/analysis")
    assert res.status_code == 200, res.text
    return dict(res.json())


def dividends(client: TestClient) -> dict[str, Any]:
    res = client.get("/api/portfolio/dividends")
    assert res.status_code == 200, res.text
    return dict(res.json())


def add_risk_free(session: Session, rate: float = 4.0) -> None:
    session.add(MacroSeries(series_id="DTB3", name="T-bill 3 meses", source="fred"))
    session.flush()
    session.add_all(
        MacroObservation(series_id="DTB3", date=d.date(), value=rate)
        for d in pd.bdate_range("2023-12-01", NOW.date())
    )
    session.commit()


def test_vacio(client: TestClient) -> None:
    assert client.get("/api/portfolio/analysis").json() is None
    assert client.get("/api/portfolio/dividends").json() is None


def test_todo_en_el_benchmark(client: TestClient, db_session: Session) -> None:
    trade(client, "buy", "2023-01-03", 1, 1, ticker="SPY")  # solo para descargar los precios
    (first,) = client.get("/api/portfolio/transactions").json()
    price = close_on(db_session, "SPY", date(2023, 1, 3))
    body = {"type": "buy", "date": "2023-01-03", "ticker": "SPY", "quantity": 10, "price": price}
    assert client.put(f"/api/portfolio/transactions/{first['id']}", json=body).status_code == 200
    add_risk_free(db_session)

    body = analysis(client)

    # Comprado al cierre: el primer día no gana nada y después sigue al índice.
    series = body["series"]
    assert series["dates"][:2] == ["2023-01-02", "2023-01-03"]
    assert series["portfolio"][:2] == pytest.approx([100, 100])
    assert series["benchmark"][0] == pytest.approx(100)
    assert series["value"][0] is None
    assert series["value"][1] == pytest.approx(10 * price)
    assert series["contributed"][-1] == pytest.approx(10 * price)

    history, bench = body["risk"]["history"], body["risk"]["benchmark"]
    assert history["sessions"] == bench["sessions"] == 252
    assert history["metrics"]["correlation"]["value"] == pytest.approx(1, abs=0.01)
    assert bench["metrics"]["beta"]["value"] == pytest.approx(1)
    assert bench["metrics"]["alpha"]["value"] == pytest.approx(0, abs=1e-9)
    assert body["risk"]["current"]["metrics"]["beta"]["value"] == pytest.approx(1, abs=0.05)
    assert body["risk"]["risk_free_note"] is None
    assert body["risk"]["short_history"] == []
    assert body["periods"]["portfolio"]["1A"] is not None
    assert body["periods"]["portfolio"]["3A"] is None  # empezó hace menos
    assert body["periods"]["benchmark"]["3A"] is None
    assert body["correlations"] is None  # una sola posición


def test_asignacion_con_efectivo(client: TestClient) -> None:
    post(client, type="deposit", date="2024-01-02", amount=10000)
    trade(client, "buy", "2024-01-03", 10, 100)
    trade(client, "buy", "2024-01-03", 5, 400, ticker="SPY")
    trade(client, "buy", "2024-01-03", 1, 100, ticker="OTRO")
    trade(client, "sell", "2024-02-01", 1, 100, ticker="OTRO")

    body = analysis(client)

    assert {s["label"] for s in body["sectors"]} == {"Comunicaciones", "ETF y fondos", "Efectivo"}
    assert [p["label"] for p in body["positions"]][-1] == "Efectivo"
    assert {p["label"] for p in body["positions"]} == {"DEMO", "SPY", "Efectivo"}
    for rows in (body["sectors"], body["positions"]):
        assert sum(r["weight"] for r in rows) == pytest.approx(1)
        assert rows[-1]["kind"] == "cash"
    corr = body["correlations"]
    assert len(corr["tickers"]) == 2
    assert corr["matrix"][0][0] == pytest.approx(1)
    assert corr["matrix"][0][1] == pytest.approx(corr["matrix"][1][0])


def test_historia_corta(client: TestClient, db_session: Session) -> None:
    trade(client, "buy", "2025-02-03", 10, 100)
    trade(client, "buy", "2025-02-03", 1, 100, ticker="OTRO")
    otro = db_session.scalars(select(Instrument).where(Instrument.symbol == "OTRO")).one()
    db_session.execute(
        delete(PriceDaily).where(
            PriceDaily.instrument_id == otro.id, PriceDaily.date < date(2025, 1, 15)
        )
    )
    db_session.commit()

    body = analysis(client)

    history = body["risk"]["history"]
    assert history["sessions"] < 60
    assert history["metrics"]["volatility"] == {"value": None, "na_reason": "menos de 60 sesiones"}
    # Los pesos de hoy sí tienen un año de precios; OTRO empezó después.
    assert body["risk"]["current"]["metrics"]["volatility"]["value"] > 0
    assert body["risk"]["short_history"] == ["OTRO"]
    assert body["correlations"]["matrix"][0][1] is None
    assert "R_f = 0" in body["risk"]["risk_free_note"]


def test_menos_de_un_anio_no_anualiza_el_alfa(client: TestClient) -> None:
    trade(client, "buy", "2024-09-03", 10, 100)

    metrics = analysis(client)["risk"]["history"]["metrics"]

    assert metrics["volatility"]["value"] is not None
    assert metrics["alpha"] == {"value": None, "na_reason": "menos de un año de historia"}


def test_todo_vendido(client: TestClient) -> None:
    trade(client, "buy", "2024-09-03", 10, 100)
    trade(client, "sell", "2024-10-01", 10, 110)

    body = analysis(client)
    assert body["risk"]["current"] is None
    assert [p["label"] for p in body["positions"]] == ["Efectivo"]


def test_dividendos(client: TestClient, db_session: Session) -> None:
    trade(client, "buy", "2024-03-01", 10, 100)
    trade(client, "buy", "2024-03-01", 4, 50, ticker="OTRO")
    trade(client, "sell", "2024-06-03", 4, 60, ticker="OTRO")
    demo = db_session.scalars(select(Instrument).where(Instrument.symbol == "DEMO")).one()
    db_session.add_all(
        CalendarEvent(
            instrument_id=demo.id,
            date=day,
            type="ex_dividend",
            details={"amount": 0.3},
            source="yfinance",
        )
        for day in (date(2025, 2, 3), date(2025, 5, 5))
    )
    db_session.commit()
    fixed = post(client, type="dividend", date="2025-02-20", ticker="DEMO", amount=2.25)

    body = dividends(client)

    # DEMO: may, ago y nov de 2024 ($2.50) y feb de 2025 corregido; OTRO: solo mayo ($1.00).
    assert [(r["date"], r["ticker"], r["amount"]) for r in body["rows"]] == [
        ("2025-02-03", "DEMO", 2.25),
        ("2024-11-04", "DEMO", 2.5),
        ("2024-08-05", "DEMO", 2.5),
        ("2024-05-06", "OTRO", 1.0),
        ("2024-05-06", "DEMO", 2.5),
    ]
    latest = body["rows"][0]
    assert (latest["calculated"], latest["transaction_id"]) == (2.5, fixed["id"])
    assert body["received"] == body["last_12m"] == pytest.approx(10.75)
    assert body["months"][0] == {"month": "2024-05", "amount": 3.5}
    assert [m["month"] for m in body["months"]][-1] == "2025-03"
    assert len(body["months"]) == 11

    (row,) = body["tickers"]  # OTRO ya no está en cartera
    assert (row["dps_ttm"], row["projected"]) == (1.0, 10.0)
    assert row["yield_on_cost"] == pytest.approx(0.01)
    assert body["projected_12m"] == 10
    assert body["upcoming"] == [
        {
            "ticker": "DEMO",
            "name": "Demo Corp",
            "date": "2025-05-05",
            "per_share": 0.3,
            "estimated": pytest.approx(3.0),
        }
    ]


def test_proyeccion_con_precios_atrasados(client: TestClient, db_session: Session) -> None:
    """Con cierres hasta el 31-ene falta el dividendo de feb-2025, pero cuenta el de feb-2024."""
    trade(client, "buy", "2024-03-01", 10, 100)
    demo = db_session.scalars(select(Instrument).where(Instrument.symbol == "DEMO")).one()
    late = date(2025, 1, 31)
    for table in (PriceDaily, CorporateAction):
        db_session.execute(delete(table).where(table.instrument_id == demo.id, table.date > late))
    db_session.commit()

    assert dividends(client)["projected_12m"] == 10
