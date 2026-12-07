"""Snapshot de la lista de interés: mismos valores que la ficha, solo con datos guardados."""

from datetime import UTC, datetime

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models import News
from app.services import company_data as cd
from app.services.ratios import NA_ESTIMATES, RATIO_KEYS
from app.services.snapshot import (
    NA_ETF,
    compute_snapshot,
    golden_cross_sessions,
    latest_snapshots,
    load_context,
    refresh_snapshots,
)
from tests.api.conftest import Fakes


def test_golden_cross_cuenta_sesiones_desde_el_cruce() -> None:
    slow = pd.Series([10.0] * 6)
    assert golden_cross_sessions(pd.Series([9, 9, 11, 12, 12, 13.0]), slow) == 3
    assert golden_cross_sessions(pd.Series([9, 9, 9, 9, 9, 11.0]), slow) == 0
    assert golden_cross_sessions(pd.Series([11, 12, 13, 9, 9, 9.0]), slow) is None  # bajista
    assert golden_cross_sessions(pd.Series([11.0] * 6), slow) is None  # cruce fuera de la historia
    assert golden_cross_sessions(pd.Series([None, 9, 11.0]), pd.Series([None, 10, 10.0])) == 0


@pytest.mark.db
def test_snapshot_coincide_con_la_ficha(
    client: TestClient, db_session: Session, fakes: Fakes
) -> None:
    summary = client.get("/api/companies/DEMO/summary").json()
    ratios = client.get("/api/companies/DEMO/ratios").json()
    inst = cd.get_instrument(db_session, "DEMO")
    assert inst is not None

    snap = compute_snapshot(db_session, inst, load_context(db_session))

    assert snap is not None
    values = snap["values"]
    assert snap["as_of"] == summary["price"]["date"]
    # La industria de Finnhub ("Media") manda sobre el SIC 3571 (que diría Tecnología).
    assert snap["sector"] == "Comunicaciones"
    assert snap["industry"] == "Medios e internet"
    assert (summary["sector"], summary["industry"]) == ("Comunicaciones", "Medios e internet")
    assert values["price"] == pytest.approx(summary["price"]["last"])
    assert values["change_1d"] == pytest.approx(summary["price"]["change_pct"])
    assert values["beta"] == pytest.approx(summary["kpis"]["beta"]["value"])
    by_key = {m["key"]: m for g in ratios["groups"] for m in g["metrics"]}
    assert set(RATIO_KEYS) <= set(values)
    for key in ("pe", "market_cap", "ev_ebitda", "roe", "revenue_growth", "shareholder_yield"):
        assert values[key] == pytest.approx(by_key[key]["value"]), key
    assert values["peg"] is None
    assert snap["na"]["peg"] == NA_ESTIMATES
    assert snap["na"]["revenue_cagr_10y"] == "historia insuficiente"
    assert isinstance(snap["flags"]["above_sma200"], bool)
    assert values["return_1y"] is not None
    assert values["return_5y"] is not None  # historia desde 2018
    assert 50 <= len(snap["spark"]) <= 54


@pytest.mark.db
def test_snapshot_de_etf_y_guardado(client: TestClient, db_session: Session) -> None:
    client.get("/api/companies/SPY/summary")
    client.get("/api/companies/DEMO/summary")
    spy, demo = cd.get_instrument(db_session, "SPY"), cd.get_instrument(db_session, "DEMO")
    assert spy is not None
    assert demo is not None

    assert refresh_snapshots(db_session, [spy, demo]) == 2
    snaps = latest_snapshots(db_session, [spy.id, demo.id])

    etf = snaps[spy.id]
    assert etf["values"]["market_cap"] is None
    assert etf["na"]["market_cap"] == NA_ETF
    assert etf["values"]["dividend_yield"] > 0
    assert etf["sector"] is None
    assert snaps[demo.id]["values"]["pe"] > 0
    assert latest_snapshots(db_session, []) == {}


@pytest.mark.db
def test_snapshot_con_sentimiento_de_7_dias(
    client: TestClient, db_session: Session, fakes: Fakes
) -> None:
    fakes.finnhub.extra_news = [
        ("https://n/3", datetime(2025, 3, 3, 16, tzinfo=UTC), "Demo cae 3 %"),
        ("https://n/4", datetime(2025, 2, 27, 16, tzinfo=UTC), "Demo firma un contrato"),
        ("https://n/5", datetime(2025, 3, 2, 16, tzinfo=UTC), "El mercado sube"),  # no es DEMO
    ]
    inst = client.post("/api/watchlist", json={"ticker": "DEMO"}).json()
    assert inst["na"]["news_sentiment_7d"] == "sin noticias descargadas"

    client.get("/api/companies/DEMO/news")  # descarga y califica
    demo = cd.get_instrument(db_session, "DEMO")
    assert demo is not None
    ctx = load_context(db_session, fakes.now)
    snap = compute_snapshot(db_session, demo, ctx)

    assert snap is not None
    # 7 días que terminan hoy (3-mar): 3-mar (−0.7), 1-mar (+0.8) y 27-feb (+0.05). El 20-feb no.
    assert snap["values"]["news_count_7d"] == 3
    assert snap["values"]["news_sentiment_7d"] == pytest.approx((-0.7 + 0.8 + 0.05) / 3)

    db_session.execute(delete(News).where(News.url == "https://n/3"))
    snap = compute_snapshot(db_session, demo, ctx)
    assert snap is not None
    assert snap["values"]["news_sentiment_7d"] is None
    assert snap["na"]["news_sentiment_7d"] == "menos de 3 titulares que la mencionen en 7 días"
    assert snap["values"]["news_count_7d"] == 2

    spy = client.post("/api/watchlist", json={"ticker": "SPY"}).json()
    assert spy["na"]["news_sentiment_7d"] == "no aplica a ETF"
