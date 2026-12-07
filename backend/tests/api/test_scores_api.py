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

    m = body["beneish"]
    # Crece 10 % parejo: todos los índices en 1 salvo ventas (1.1) y devengos; DEMO no reporta
    # gasto de venta y administración, así que SGAI se toma como 1.
    tata = (0.15 - 0.22) * 440 / 1000
    expected = -4.84 + 0.920 + 0.528 + 0.404 + 0.892 * 1.1 + 0.115 - 0.172 - 0.327 + 4.679 * tata
    assert (m["fiscal_year"], m["threshold"], m["na_reason"]) == (2024, -1.78, None)
    assert m["value"] == pytest.approx(expected)
    assert m["flagged"] is False
    by_key = {i["key"]: i for i in m["indices"]}
    assert list(by_key) == ["dsri", "gmi", "aqi", "sgi", "depi", "sgai", "lvgi", "tata"]
    assert by_key["sgi"]["value"] == pytest.approx(1.1)
    assert by_key["sgi"]["contribution"] == pytest.approx(0.892 * 1.1)
    assert (by_key["sgai"]["value"], by_key["sgai"]["neutral"]) == (1.0, True)
    assert by_key["tata"]["value"] == pytest.approx(tata)
    assert (by_key["dsri"]["typical"], by_key["dsri"]["manipulators"]) == (1.031, 1.465)
    assert by_key["dsri"]["label"] == "Días de cobranza (DSRI)"
    history = [h["value"] for h in m["history"]]
    assert history[0] is None  # 2019 no tiene año anterior
    assert history[1:] == pytest.approx([expected] * 5)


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
    m = client.get("/api/companies/DEMO/scores").json()["beneish"]
    assert item["values"]["beneish_m"] == pytest.approx(m["value"])
    assert item["altman_zone"] == z["zone"]

    etf = client.post("/api/watchlist", json={"ticker": "SPY"}).json()
    assert etf["values"]["piotroski"] is None
    assert etf["na"]["altman_z"] == "Los ETF no tienen estados financieros"
    assert etf["na"]["beneish_m"] == "Los ETF no tienen estados financieros"


def test_scores_faltantes_se_calculan_al_pedirlos(client: TestClient, db_session: Session) -> None:
    # Empresa normalizada antes de existir la tabla scores.
    client.get("/api/companies/DEMO/summary")
    db_session.execute(delete(Score))
    db_session.commit()

    body = client.get("/api/companies/DEMO/scores").json()

    assert body["piotroski"]["score"] == 4
    assert len(body["altman"]["history"]) == 6
    assert db_session.scalar(select(func.count()).select_from(Score)) == 18


def test_m_score_faltante_se_calcula_al_pedirlo(client: TestClient, db_session: Session) -> None:
    # Empresa con F-Score y Z guardados antes de existir el M-Score (3.4).
    client.get("/api/companies/DEMO/summary")
    db_session.execute(delete(Score).where(Score.score == "beneish_m"))
    db_session.commit()

    body = client.get("/api/companies/DEMO/scores").json()

    assert body["beneish"]["value"] is not None
    assert len(body["beneish"]["history"]) == 6
    assert db_session.scalar(select(func.count()).select_from(Score)) == 18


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
