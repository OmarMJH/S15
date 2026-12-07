"""Analistas, insiders, eventos y noticias (2.6) con proveedores falsos."""

from datetime import UTC, date, datetime

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.events import dividends_by_year
from tests.api.conftest import Fakes

pytestmark = pytest.mark.db


def test_analistas(client: TestClient, fakes: Fakes) -> None:
    body = client.get("/api/companies/DEMO/analysts").json()

    assert body["available"]
    assert [r["period"] for r in body["recommendations"]] == ["2025-02-01", "2025-03-01"]
    target = body["price_target"]
    assert (target["mean"], target["analysts"]) == (120.0, 20)
    assert target["upside_mean"] == pytest.approx(120.0 / body["price"] - 1)
    q3, q4 = body["surprises"]
    assert (q3["surprise_pct"], q4["surprise_pct"]) == (0.10, -0.04)  # en fracción
    assert q4["report_date"] is None  # el calendario aún no se pidió en esta vista
    assert [e["period"] for e in body["estimates"]] == ["0q", "+1y"]
    assert body["estimates"][0]["label"] == "Trimestre actual"
    assert body["estimates"][0]["revisions"]["up_30d"] == 4
    assert body["warnings"] == []

    client.get("/api/companies/DEMO/analysts")
    assert fakes.finnhub.calls["recommendation"] == 1  # 24 h de vigencia


def test_insiders_institucionales_y_short_interest(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/ownership").json()

    sale, buy, exercise = body["insiders"]
    assert (sale["name"], sale["title"], sale["code_label"]) == (
        "Pérez Ana",
        "Chief Financial Officer",  # del roster de yfinance
        "Venta en mercado",
    )
    assert sale["value"] == 150_000.0
    assert buy["title"] is None
    assert exercise["derivative"]
    months = {m["month"]: m for m in body["insider_months"]}
    assert len(months) == 24
    assert (months["2025-01-01"]["bought"], months["2025-02-01"]["sold"]) == (50_000.0, 150_000.0)
    assert months["2025-02-01"]["net"] == -150_000.0
    assert body["summary"]["institutions_pct"] == 0.65
    assert [h["holder"] for h in body["holders"]] == ["Vanguard", "BlackRock"]
    assert [s["settlement_date"] for s in body["short_interest"]] == ["2025-01-15", "2025-02-14"]


def test_eventos_proximos_y_recientes(client: TestClient) -> None:
    client.get("/api/companies/DEMO/summary")  # precios y dividendos

    body = client.get("/api/companies/DEMO/events").json()

    upcoming = [(e["date"], e["type"]) for e in body["upcoming"]]
    assert upcoming == [
        ("2025-04-30", "earnings"),
        ("2025-05-05", "ex_dividend"),
        ("2025-05-15", "dividend_payment"),
    ]
    assert body["upcoming"][0]["detail"] == "T1 2025 · antes de la apertura · EPS estimado $1.30"
    assert body["upcoming"][1]["detail"] == "$0.25 por acción"
    recent = {e["type"] for e in body["recent"]}
    assert {"earnings", "dividend"} <= recent
    years = body["dividends_by_year"]
    assert years[-1]["partial"]
    assert years[-2]["dps"] == pytest.approx(1.0)  # 4 pagos de 0.25 en el sintético


def test_la_fecha_de_reporte_llega_con_el_calendario(client: TestClient) -> None:
    client.get("/api/companies/DEMO/events")

    body = client.get("/api/companies/DEMO/analysts").json()

    assert body["surprises"][-1]["report_date"] == "2025-02-01"


def test_noticias(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/news").json()

    assert [n["headline"] for n in body["items"]] == ["Demo sube", "Demo reporta"]
    assert body["items"][0]["publisher"] == "Reuters"


def test_noticias_con_sentimiento(client: TestClient, fakes: Fakes) -> None:
    fakes.finnhub.extra_news = [
        ("https://n/3", datetime(2025, 3, 3, 16, tzinfo=UTC), "Mercados: el petróleo cae"),
        ("https://n/4", datetime(2025, 3, 2, 16, tzinfo=UTC), "DEMO beats estimates"),
    ]

    body = client.get("/api/companies/DEMO/news").json()

    by_headline = {n["headline"]: n for n in body["items"]}
    up = by_headline["Demo sube"]
    assert (up["sentiment"], up["sentiment_score"], up["mentions"]) == ("positiva", 0.8, True)
    # No menciona a DEMO: se califica pero no cuenta para el índice.
    other = by_headline["Mercados: el petróleo cae"]
    assert (other["sentiment"], other["mentions"]) == ("negativa", False)
    s = body["sentiment"]
    assert (s["model"], s["names"], s["min_news"]) == ("modelo de prueba", ["DEMO"], 3)
    assert (s["total"], s["mentioning"], s["unscored"], s["note"]) == (4, 3, 0, None)
    week = s["week"]
    # 3-mar (hoy en Nueva York), 2-mar y 1-mar están en la semana; el 20-feb no.
    assert (week["days"], week["count"], week["positive"], week["neutral"]) == (7, 2, 2, 0)
    assert week["average"] is None  # menos de 3 titulares
    month = s["month"]
    assert (month["count"], month["positive"], month["neutral"]) == (3, 2, 1)
    assert month["average"] == pytest.approx((0.8 + 0.8 + 0.05) / 3)
    daily = s["daily"]
    assert len(daily) == 30
    assert daily[-1]["date"] == "2025-03-03"
    assert (daily[-1]["count"], daily[-2]["count"], daily[-3]["count"]) == (0, 1, 1)
    assert daily[-2]["average"] == pytest.approx(0.8)

    only = client.get("/api/companies/DEMO/news", params={"only_mentions": True}).json()
    assert [n["headline"] for n in only["items"]] == [
        "DEMO beats estimates",
        "Demo sube",
        "Demo reporta",
    ]


def test_noticias_sin_modelo_lo_dicen(client: TestClient, fakes: Fakes) -> None:
    fakes.sentiment.unavailable = "no se pudo descargar el modelo de sentimiento (ConnectError)"

    body = client.get("/api/companies/DEMO/news").json()

    assert [n["sentiment"] for n in body["items"]] == [None, None]
    assert body["sentiment"]["unscored"] == 2
    assert "ConnectError" in body["sentiment"]["note"]
    assert body["sentiment"]["month"]["count"] == 0

    fakes.sentiment.unavailable = None  # vuelve el modelo: se califican las pendientes
    again = client.get("/api/companies/DEMO/news").json()
    assert again["sentiment"]["note"] is None
    assert [n["sentiment"] for n in again["items"]] == ["positiva", "neutral"]


def test_un_etf_no_tiene_analistas(client: TestClient, fakes: Fakes) -> None:
    analysts = client.get("/api/companies/SPY/analysts").json()
    owners = client.get("/api/companies/SPY/ownership").json()

    assert not analysts["available"]
    assert "ETF" in analysts["note"]
    assert not owners["available"]
    assert fakes.finnhub.calls == {}


def test_sin_finnhub_lo_dice(client: TestClient, fakes: Fakes) -> None:
    fakes.finnhub.configured = False

    body = client.get("/api/companies/DEMO/analysts").json()

    assert any("FINNHUB_API_KEY" in w for w in body["warnings"])
    assert body["price_target"]["mean"] == 120.0  # yfinance sí respondió


def test_dps_por_anio() -> None:
    dividends = pd.Series(
        [0.2, 0.2, 0.25, 0.25, 0.3],
        index=pd.to_datetime(
            ["2023-03-01", "2023-09-01", "2024-03-01", "2024-09-01", "2025-03-01"]
        ),
    )

    years = dividends_by_year(dividends, date(2025, 6, 1))

    assert [(y.year, y.payments, y.partial) for y in years] == [
        (2023, 2, False),
        (2024, 2, False),
        (2025, 1, True),
    ]
    assert years[1].growth == pytest.approx(0.25)
    assert years[2].growth is None  # año en curso: aún pueden faltar pagos


def test_cargo_del_insider_con_nombres_escritos_distinto() -> None:
    from app.api.events import match_title, name_key

    roster = [
        (*name_key("KRESS COLETTE M."), "Chief Financial Officer"),
        (*name_key("HUANG JEN-HSUN"), "Chief Executive Officer"),
        (*name_key("JONES HARVEY C JR."), "Director"),
        (*name_key("TETER TIMOTHY S"), "General Counsel"),
    ]

    assert match_title("Kress Colette", roster) == "Chief Financial Officer"
    assert match_title("HUANG JEN HSUN", roster) == "Chief Executive Officer"
    assert match_title("JONES HARVEY C", roster) == "Director"
    assert match_title("Teter Timothy S.", roster) == "General Counsel"
    assert match_title("Kress Pedro", roster) is None  # mismo apellido, otra persona


def test_niveles_en_la_grafica(client: TestClient) -> None:
    body = client.get(
        "/api/companies/DEMO/prices", params={"range": "1A", "indicators": ["sr", "fibonacci"]}
    ).json()

    assert body["indicators"] == {}
    last = body["bars"][-1]["close"]
    assert body["levels"]
    for level in body["levels"]:
        assert level["kind"] == ("soporte" if level["price"] < last else "resistencia")
    fib = body["fibonacci"]
    assert [lv["ratio"] for lv in fib["levels"]] == [0.0, 0.236, 0.382, 0.5, 0.618, 1.0]
    assert fib["high"] == max(b["high"] for b in body["bars"])
    plain = client.get("/api/companies/DEMO/prices").json()
    assert (plain["levels"], plain["fibonacci"]) == ([], None)


def test_eventos_de_la_grafica(client: TestClient) -> None:
    client.get("/api/companies/DEMO/summary")

    body = client.get("/api/companies/DEMO/chart-events", params={"range": "1A"}).json()

    kinds = {e["type"] for e in body["events"]}
    assert {"earnings", "dividend", "insider_sell", "insider_buy"} <= kinds
    sell = next(e for e in body["events"] if e["type"] == "insider_sell")
    assert (sell["date"], sell["label"]) == ("2025-02-18", "Insiders venden $150.0 K")
    earnings = next(e for e in body["events"] if e["type"] == "earnings")
    assert earnings["date"] == "2025-02-01"
    # El 10-K del 1-feb-2025 coincide con el reporte exacto: no se marca dos veces.
    assert not any(e["type"] == "filing" and e["date"] == "2025-02-01" for e in body["events"])
    dates = [e["date"] for e in body["events"]]
    assert dates == sorted(dates)
    assert all(d >= "2024-03-03" for d in dates)
