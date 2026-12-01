"""Pares y comparador (2.5) con proveedores falsos."""

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import Fakes

pytestmark = pytest.mark.db


def test_pares_del_proveedor_y_carga_progresiva(client: TestClient, fakes: Fakes) -> None:
    first = client.get("/api/companies/DEMO/peers").json()

    assert (first["sector"], first["industry"]) == ("Comunicaciones", "Medios e internet")
    assert first["sector_etf"] == "XLC"
    assert ("XLC", None) in fakes.prices.calls  # para el rendimiento contra el sector
    assert first["source"] == "proveedor"
    assert first["peers"] == ["OTRO", "FRGN", "NOEXISTE"]
    assert first["pending"] == ["OTRO", "FRGN", "NOEXISTE"]
    assert first["rows"] == []
    assert first["company"]["ticker"] == "DEMO"
    assert first["company"]["values"]["pe"] is not None
    # Solo la empresa en el grupo: sin percentiles.
    assert first["company"]["percentiles"]["pe"] is None

    loads = {t: client.post(f"/api/compare/load/{t}").json() for t in first["pending"]}
    assert loads["OTRO"]["ok"]
    assert loads["FRGN"]["ok"]
    assert not loads["NOEXISTE"]["ok"]
    assert "NOEXISTE" in loads["NOEXISTE"]["error"]

    second = client.get("/api/companies/DEMO/peers").json()

    assert [r["ticker"] for r in second["rows"]] == ["OTRO", "FRGN"]
    assert second["pending"] == ["NOEXISTE"]
    otro = second["rows"][0]
    assert otro["industry"] == "Comercio minorista"  # su perfil se cargó con los datos
    assert otro["values"]["pe"] is None  # sin CIK: solo precio, técnico y riesgo
    # Con pares: percentil del rendimiento a 1 año y mediana de los pares (sin DEMO).
    assert second["company"]["percentiles"]["return_1y"] in (0.0, 50.0, 100.0)
    returns = sorted(r["values"]["return_1y"] for r in second["rows"])
    assert second["median"]["return_1y"] == pytest.approx(sum(returns) / 2)
    assert fakes.finnhub.peer_calls == ["DEMO"]  # la segunda vez sale de la caché


def test_pares_manuales_y_restablecer(client: TestClient, fakes: Fakes) -> None:
    client.get("/api/companies/DEMO/peers")

    saved = client.put(
        "/api/companies/DEMO/peers", json={"symbols": ["otro", "DEMO", "OTRO", "XYZ"]}
    )
    assert saved.json() == ["OTRO", "XYZ"]

    fakes.advance(40)  # pasa la vigencia de 30 días: igual no se reemplaza la lista manual
    body = client.get("/api/companies/DEMO/peers").json()
    assert (body["source"], body["peers"]) == ("manual", ["OTRO", "XYZ"])
    assert fakes.finnhub.peer_calls == ["DEMO"]

    assert client.delete("/api/companies/DEMO/peers").status_code == 204
    body = client.get("/api/companies/DEMO/peers").json()
    assert (body["source"], body["peers"]) == ("proveedor", ["OTRO", "FRGN", "NOEXISTE"])
    assert fakes.finnhub.peer_calls == ["DEMO", "DEMO"]

    bad = client.put("/api/companies/DEMO/peers", json={"symbols": ["NO VALIDO!"]})
    assert bad.status_code == 422


def test_sin_finnhub_el_sector_sale_del_sic(client: TestClient, fakes: Fakes) -> None:
    fakes.finnhub.configured = False

    summary = client.get("/api/companies/DEMO/summary").json()
    peers = client.get("/api/companies/DEMO/peers").json()

    assert (summary["sector"], summary["industry"]) == ("Tecnología", None)
    assert summary["warnings"] == []  # la industria es opcional: sin aviso
    assert peers["peers"] == []
    assert any("FINNHUB_API_KEY" in w for w in peers["warnings"])


def test_un_etf_no_tiene_pares(client: TestClient, fakes: Fakes) -> None:
    body = client.get("/api/companies/SPY/peers").json()

    assert body["peers"] == []
    assert any("ETF" in w for w in body["warnings"])
    assert fakes.finnhub.peer_calls == []


def test_comparador(client: TestClient) -> None:
    pending = client.get("/api/compare", params={"tickers": "demo,OTRO"}).json()
    assert pending["pending"] == ["DEMO", "OTRO"]

    for ticker in ("DEMO", "OTRO"):
        assert client.post(f"/api/compare/load/{ticker}").json()["ok"]
    body = client.get("/api/compare", params={"tickers": "DEMO,OTRO"}).json()

    assert [r["ticker"] for r in body["rows"]] == ["DEMO", "OTRO"]
    assert body["pending"] == []
    pcts = [r["percentiles"]["return_1y"] for r in body["rows"]]
    assert sorted(pcts) == [0.0, 100.0]
    assert {m["group"] for m in body["metrics"]} == {g["key"] for g in body["groups"]}
    too_many = client.get("/api/compare", params={"tickers": "A,B,C,D,E,F"})
    assert too_many.status_code == 422


def test_rendimiento_en_base_100(client: TestClient) -> None:
    client.post("/api/compare/load/DEMO")
    client.get("/api/companies/SPY/summary")

    body = client.get(
        "/api/compare/performance", params={"tickers": "DEMO,SPY,NADA", "range": "1A"}
    ).json()

    assert body["missing"] == ["NADA"]
    assert [s["ticker"] for s in body["series"]] == ["DEMO", "SPY"]
    for series in body["series"]:
        assert series["values"][0] == 100.0
        assert len(series["values"]) == len(body["dates"])
    weekly = client.get(
        "/api/compare/performance", params={"tickers": "DEMO", "range": "5A"}
    ).json()
    assert 255 <= len(weekly["dates"]) <= 265
