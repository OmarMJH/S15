"""Screener: presets, filtros guardados, Magic Formula y métricas nuevas del snapshot."""

import pytest
from fastapi.testclient import TestClient

from app.analytics.screener import NA_MAGIC_SECTOR, with_rankings
from app.api.schemas import RangeFilter, ScreenDefinition, ScreenSort
from app.api.screener import PRESETS, definition_errors

G5 = 1.1**5


def test_los_presets_usan_campos_del_catalogo() -> None:
    assert [p.key for p in PRESETS] == [
        "value",
        "quality",
        "growth",
        "dividends",
        "magic",
        "momentum",
    ]
    for preset in PRESETS:
        assert definition_errors(preset) == [], preset.key
        assert preset.columns
        assert preset.sort is not None


def test_errores_de_definicion() -> None:
    bad = ScreenDefinition(
        filters=[RangeFilter(field="nada"), RangeFilter(field="pe", min=20, max=10)],
        columns=["pe", "x"],
        sort=ScreenSort(field="y"),
    )
    assert definition_errors(bad) == [
        "campo desconocido en un filtro: nada",
        "pe: el mínimo es mayor que el máximo",
        "columna desconocida: x",
        "orden por un campo desconocido: y",
    ]


def _snap(sector: str | None, ey: float | None, roc: float | None) -> dict[str, object]:
    return {
        "sector": sector,
        "values": {"earnings_yield": ey, "return_on_capital": roc},
        "na": {} if ey is not None else {"earnings_yield": "EV ≤ 0"},
    }


def test_ranking_magic_formula_dentro_de_la_lista() -> None:
    snaps = {
        1: _snap("Tecnología", 0.08, 0.40),
        2: _snap("Industrial", 0.10, 0.10),
        3: _snap("Salud", 0.05, 0.30),
        4: _snap("Financiero", 0.20, 0.90),
        5: _snap("Tecnología", None, 0.50),
    }

    out = with_rankings(snaps)  # type: ignore[arg-type]

    ranks = {iid: s["values"]["magic_formula_rank"] for iid, s in out.items()}
    assert ranks == {1: 1.0, 2: 2.0, 3: 3.0, 4: None, 5: None}
    assert out[4]["na"]["magic_formula_rank"] == NA_MAGIC_SECTOR
    assert out[5]["na"]["magic_formula_rank"] == "EV ≤ 0"
    assert "magic_formula_rank" not in snaps[1]["values"]  # type: ignore[operator]


@pytest.mark.db
def test_snapshot_con_metricas_del_screener(client: TestClient) -> None:
    item = client.post("/api/watchlist", json={"ticker": "DEMO"}).json()
    values = item["values"]

    assert values["return_on_capital"] == pytest.approx(0.2 * 440 / (100 + 400))
    assert values["operating_margin_stability"] == pytest.approx(0.0, abs=1e-12)  # margen fijo
    listed = client.get("/api/watchlist").json()["items"][0]
    assert listed["values"]["magic_formula_rank"] == 1.0
    meta = client.get("/api/screener/meta").json()
    assert {p["key"] for p in meta["presets"]} >= {"value", "magic"}
    keys = {f["key"] for g in meta["groups"] for f in g["fields"]}
    assert keys <= set(listed["values"])


@pytest.mark.db
def test_filtros_guardados(client: TestClient) -> None:
    body = {
        "name": "  Dividendos  baratos ",
        "filters": [
            {"kind": "range", "field": "dividend_yield", "min": 0.03},
            {"kind": "flag", "field": "above_sma200"},
            {"kind": "in", "field": "sector", "values": ["Tecnología", "Salud"]},
        ],
        "columns": ["dividend_yield", "pe"],
        "sort": {"field": "dividend_yield", "desc": True},
    }
    created = client.post("/api/screens", json=body)
    assert created.status_code == 201
    screen = created.json()
    assert screen["name"] == "Dividendos baratos"
    assert screen["filters"][1] == {"kind": "flag", "field": "above_sma200"}
    assert screen["filters"][0]["max"] is None

    assert (
        client.post("/api/screens", json={**body, "name": "dividendos BARATOS"}).status_code == 409
    )
    bad = client.post("/api/screens", json={**body, "name": "x", "columns": ["nada"]})
    assert bad.status_code == 422
    assert "columna desconocida: nada" in bad.json()["detail"]
    wrong_kind = client.post(
        "/api/screens", json={**body, "name": "y", "filters": [{"kind": "otro", "field": "pe"}]}
    )
    assert wrong_kind.status_code == 422

    replaced = client.put(
        f"/api/screens/{screen['id']}", json={**body, "name": "Renta", "filters": []}
    ).json()
    assert (replaced["name"], replaced["filters"]) == ("Renta", [])
    assert [s["name"] for s in client.get("/api/screens").json()] == ["Renta"]
    assert client.put("/api/screens/999", json=body).status_code == 404

    assert client.delete(f"/api/screens/{screen['id']}").status_code == 204
    assert client.get("/api/screens").json() == []
    assert client.delete(f"/api/screens/{screen['id']}").status_code == 404
