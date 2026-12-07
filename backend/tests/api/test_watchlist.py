"""API de la lista de interés, etiquetas y "Actualizar ahora"."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.db.models import JobRequest
from app.services.snapshot import NA_ETF
from tests.api.conftest import Fakes

pytestmark = pytest.mark.db


def test_agregar_descarga_y_arma_el_snapshot(client: TestClient, fakes: Fakes) -> None:
    res = client.post("/api/watchlist", json={"ticker": "demo", "notes": " vigilar margen "})

    assert res.status_code == 201
    item = res.json()
    # Sector por la industria de Finnhub ("Media"), cargada al agregarlo.
    assert (item["ticker"], item["name"], item["sector"]) == ("DEMO", "Demo Corp", "Comunicaciones")
    assert item["notes"] == "vigilar margen"
    assert item["as_of"] == "2025-03-03"
    assert item["values"]["pe"] > 0
    assert item["values"]["market_cap"] > 0
    assert item["na"]["peg"].startswith("requiere estimados")
    assert len(item["spark"]) > 40
    assert {s for s, _ in fakes.prices.calls} == {"DEMO", "SPY"}  # SPY para la beta

    again = client.post("/api/watchlist", json={"ticker": "DEMO"})
    assert again.status_code == 200
    assert [i["ticker"] for i in client.get("/api/watchlist").json()["items"]] == ["DEMO"]


def test_etf_sin_fundamentales(client: TestClient) -> None:
    item = client.post("/api/watchlist", json={"ticker": "SPY"}).json()

    assert item["type"] == "etf"
    assert item["values"]["market_cap"] is None
    assert item["na"]["market_cap"] == NA_ETF
    assert item["values"]["dividend_yield"] > 0


@pytest.mark.parametrize(
    ("ticker", "status", "detail"),
    [("NOEXISTE", 404, "No se pudieron obtener precios de NOEXISTE"), ("A$B", 422, "inválido")],
)
def test_agregar_ticker_invalido(client: TestClient, ticker: str, status: int, detail: str) -> None:
    res = client.post("/api/watchlist", json={"ticker": ticker})

    assert res.status_code == status
    assert detail in res.json()["detail"]
    assert client.get("/api/watchlist").json()["items"] == []


def test_etiquetas_y_notas(client: TestClient) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    first = client.post("/api/tags", json={"name": " dividendos  crecientes "}).json()
    second = client.post("/api/tags", json={"name": "tecnología", "color": 4}).json()

    assert (first["name"], first["color"]) == ("dividendos crecientes", 1)
    assert second["color"] == 4
    assert client.post("/api/tags", json={"name": "Dividendos Crecientes"}).status_code == 409
    assert client.post("/api/tags", json={"name": "   "}).status_code == 422
    assert client.post("/api/tags", json={"name": "x"}).json()["color"] == 2  # primer libre

    item = client.patch(
        "/api/watchlist/demo", json={"tags": [second["id"], first["id"]], "notes": "  "}
    ).json()
    assert item["tags"] == sorted([first["id"], second["id"]])
    assert item["notes"] is None
    tags = {t["name"]: t for t in client.get("/api/tags").json()}
    assert tags["tecnología"]["count"] == 1

    # Sin `notes` en el cuerpo, las notas no cambian.
    client.patch("/api/watchlist/DEMO", json={"notes": "comprar bajo $250"})
    assert client.patch("/api/watchlist/DEMO", json={"tags": []}).json()["notes"] == (
        "comprar bajo $250"
    )

    assert client.patch("/api/watchlist/DEMO", json={"tags": [999]}).status_code == 422
    renamed = client.patch(f"/api/tags/{first['id']}", json={"name": "dividendos"}).json()
    assert renamed["name"] == "dividendos"
    assert client.patch(f"/api/tags/{first['id']}", json={"name": "X"}).status_code == 409
    assert client.patch("/api/tags/999", json={"color": 3}).status_code == 404

    client.patch("/api/watchlist/DEMO", json={"tags": [first["id"]]})
    assert client.delete(f"/api/tags/{first['id']}").status_code == 204
    assert client.get("/api/watchlist").json()["items"][0]["tags"] == []
    assert client.delete(f"/api/tags/{first['id']}").status_code == 404


def test_quitar(client: TestClient) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})

    assert client.delete("/api/watchlist/DEMO").status_code == 204
    assert client.get("/api/watchlist").json()["items"] == []
    assert client.delete("/api/watchlist/DEMO").status_code == 404
    assert client.patch("/api/watchlist/DEMO", json={"notes": "x"}).status_code == 404


def test_actualizar_ahora_no_duplica_solicitudes(client: TestClient, db_session: Session) -> None:
    status = client.get("/api/jobs").json()
    assert status["request"] is None
    assert [j["job"] for j in status["jobs"]] == [
        "filings",
        "precios_macro",
        "analistas_eventos",
        "cotizaciones",
        "mantenimiento",
    ]
    assert status["jobs"][1]["schedule"] == "días hábiles de NYSE, 18:30 (Nueva York)"
    assert status["jobs"][3]["schedule"] == "cada 1 h en horario de NYSE"
    assert [j["manual"] for j in status["jobs"]] == [True, True, True, True, False]

    first = client.post("/api/jobs/refresh")
    assert first.status_code == 202
    assert first.json()["state"] == "queued"
    second = client.post("/api/jobs/refresh")
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]

    db_session.execute(update(JobRequest).values(picked_at=JobRequest.requested_at))
    db_session.commit()
    assert client.get("/api/jobs").json()["request"]["state"] == "running"
    db_session.execute(update(JobRequest).values(done_at=JobRequest.requested_at))
    db_session.commit()
    assert client.get("/api/jobs").json()["request"]["state"] == "done"

    third = client.post("/api/jobs/refresh")
    assert third.status_code == 202
    assert third.json()["id"] != first.json()["id"]


def test_openapi_documenta_lista_y_jobs(client: TestClient) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]
    for path in ("/api/watchlist", "/api/watchlist/{ticker}", "/api/tags", "/api/jobs/refresh"):
        assert path in paths, path


def test_catalogo_de_campos(client: TestClient) -> None:
    meta = client.get("/api/screener/meta").json()

    groups = {g["key"]: g for g in meta["groups"]}
    assert list(groups)[:3] == ["precio", "tecnico", "riesgo"]
    assert {"valoracion", "accionista"} <= set(groups)
    first = groups["precio"]["fields"][0]
    assert first == {"key": "price", "label": "Precio", "format": "per_share"}
    assert [f["key"] for f in meta["flags"]] == ["above_sma200", "golden_cross", "macd_bullish"]
    # Cada campo del catálogo viene en el snapshot.
    item = client.post("/api/watchlist", json={"ticker": "DEMO"}).json()
    keys = {f["key"] for g in meta["groups"] for f in g["fields"]}
    assert keys <= set(item["values"])
    assert {f["key"] for f in meta["flags"]} <= set(item["flags"])
