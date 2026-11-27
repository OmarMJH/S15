"""Endpoint de scores y su paso por el snapshot de la lista."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import MetricsSnapshot, Score
from app.services.snapshot import SNAPSHOT_VERSION

pytestmark = pytest.mark.db

G5 = 1.1**5  # DEMO crece 10 % al año desde 2019


def test_scores_de_demo(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/scores").json()

    assert body["available"] is True
    f = body["piotroski"]
    assert (f["fiscal_year"], f["score"], f["evaluated"], f["na_reason"]) == (2024, 4, 9, None)
    passed = {c["key"] for c in f["criteria"] if c["passed"]}
    # Crece parejo: márgenes, rotación y apalancamiento iguales no cuentan como mejora.
    assert passed == {"roa_positive", "cfo_positive", "accruals", "no_dilution"}
    roa = next(c for c in f["criteria"] if c["key"] == "roa_positive")
    assert roa["current"] == pytest.approx(66 / (1000 / 1.1))
    assert roa["format"] == "percent"
    assert [h["value"] for h in f["history"]] == [None, None, 4, 4, 4, 4]

    z = body["altman"]
    assert (z["model"], z["label"]) == ("Z", "Z original (manufactura)")  # SIC 3571
    price = client.get("/api/companies/DEMO/summary").json()["price"]["last"]
    x4 = price * 10 / (600 * G5)
    assert z["value"] == pytest.approx(1.2 * 0.1 + 1.4 * 0.25 + 3.3 * 0.088 + 0.6 * x4 + 0.44)
    assert z["zone"] in {"segura", "gris", "peligro"}
    assert (z["safe_above"], z["distress_below"]) == (2.99, 1.81)
    assert [c["key"] for c in z["components"]] == ["x1", "x2", "x3", "x4", "x5"]
    assert len(z["history"]) == 6
    assert all(h["value"] is not None and h["zone"] for h in z["history"])


def test_scores_de_emisor_20f(client: TestClient) -> None:
    body = client.get("/api/companies/FRGN/scores").json()

    assert body["available"] is False
    assert body["note"] == "No disponibles (reporta 20-F)"
    assert body["piotroski"] is None


def test_scores_en_la_lista(client: TestClient) -> None:
    item = client.post("/api/watchlist", json={"ticker": "DEMO"}).json()
    z = client.get("/api/companies/DEMO/scores").json()["altman"]

    assert item["values"]["piotroski"] == 4
    assert item["values"]["altman_z"] == pytest.approx(z["value"])
    assert item["altman_zone"] == z["zone"]

    etf = client.post("/api/watchlist", json={"ticker": "SPY"}).json()
    assert etf["values"]["piotroski"] is None
    assert etf["na"]["altman_z"] == "Los ETF no tienen estados financieros"


def test_scores_faltantes_se_calculan_al_pedirlos(client: TestClient, db_session: Session) -> None:
    # Empresa normalizada antes de existir la tabla scores.
    client.get("/api/companies/DEMO/summary")
    db_session.execute(delete(Score))
    db_session.commit()

    body = client.get("/api/companies/DEMO/scores").json()

    assert body["piotroski"]["score"] == 4
    assert len(body["altman"]["history"]) == 6
    assert db_session.scalar(select(func.count()).select_from(Score)) == 12


def test_snapshot_de_version_anterior_se_recalcula(client: TestClient, db_session: Session) -> None:
    client.post("/api/watchlist", json={"ticker": "DEMO"})
    snap = db_session.scalars(select(MetricsSnapshot)).one()
    snap.metrics = {"version": 1, "as_of": snap.metrics["as_of"], "values": {"pe": 1.0}}
    db_session.commit()

    item = client.get("/api/watchlist").json()["items"][0]

    assert item["values"]["pe"] != 1.0
    assert "piotroski" in item["values"]
    db_session.refresh(snap)
    assert snap.metrics["version"] == SNAPSHOT_VERSION
