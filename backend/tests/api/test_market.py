"""Dashboard de mercado (2.7) con proveedores falsos."""

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.services.market import ALL_SERIES, MARKET_SYMBOLS, transform
from tests.api.conftest import Fakes

pytestmark = pytest.mark.db


def test_sin_datos_lista_lo_pendiente_y_se_llena_por_partes(
    client: TestClient, fakes: Fakes
) -> None:
    empty = client.get("/api/market").json()

    assert empty["indices"] == []
    assert empty["pending_symbols"] == MARKET_SYMBOLS
    assert empty["pending_series"] == ALL_SERIES
    assert fakes.prices.calls == []  # GET no descarga nada

    assert client.post("/api/compare/load/QQQ").json()["ok"]
    assert client.post("/api/market/series/DGS10").json()["value"] == 4.0
    body = client.get("/api/market").json()

    assert [q["symbol"] for q in body["indices"]] == ["QQQ"]
    qqq = body["indices"][0]
    assert qqq["name"] == "Nasdaq 100"
    assert set(qqq["returns"]) == {"1D", "1S", "1M", "3M", "YTD", "1A"}
    assert 50 <= len(qqq["spark"]) <= 54
    assert "QQQ" not in body["pending_symbols"]
    assert "DGS10" not in body["pending_series"]
    dgs10 = next(m for m in body["macro"] if m["series_id"] == "DGS10")
    assert (dgs10["last"]["value"], dgs10["unit"]) == (4.0, "percent")
    assert dgs10["previous"] is not None  # serie diaria: hace un mes
    curve = {p["label"]: p["value"] for p in body["yield_curve"]["today"]}
    assert curve["10A"] == 4.0
    assert curve["2A"] is None


def test_solo_series_del_dashboard(client: TestClient) -> None:
    assert client.post("/api/market/series/NOEXISTE").status_code == 404


def test_lista_ganadoras_y_eventos(client: TestClient) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    client.get("/api/companies/DEMO/events")  # calendario y dividendos

    body = client.get("/api/market").json()

    movers = body["gainers"] + body["losers"]
    assert [m["ticker"] for m in movers] == ["DEMO"]
    events = [(e["ticker"], e["date"], e["type"]) for e in body["events"]]
    assert events == [("DEMO", "2025-04-30", "earnings")]  # el ex-dividendo cae a 63 días


def test_transformaciones() -> None:
    monthly = pd.Series(
        [100.0 + i for i in range(25)], index=pd.date_range("2023-01-01", periods=25, freq="MS")
    )
    yoy = transform(monthly, "yoy")
    assert yoy.index[0] == pd.Timestamp("2024-01-01")
    assert yoy.iloc[0] == pytest.approx((112 / 100 - 1) * 100)

    quarterly = pd.Series(
        [100.0, 101.0, 102.01], index=pd.date_range("2024-01-01", periods=3, freq="QS")
    )
    qoq = transform(quarterly, "qoq_annualized")
    assert qoq.iloc[0] == pytest.approx((1.01**4 - 1) * 100)
    assert len(qoq) == 2
