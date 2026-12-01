"""Valoración de DEMO: supuestos precargados, DCF, recálculo, múltiplos y escenarios."""

import math

import pytest
from fastapi.testclient import TestClient

from app.analytics.valuation import DcfAssumptions, capm, dcf, wacc

pytestmark = pytest.mark.db

G5 = 1.1**5  # DEMO crece 10 % al año desde 2019; los datos de 2024 son 1.1^5 veces los de 2019
REVENUE = 440 * G5


def test_supuestos_precargados_y_dcf(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/valuation").json()

    assert body["available"] is True
    d = body["defaults"]
    assert d["growth_high"] == pytest.approx(0.10)  # CAGR de ingresos de 5 años
    assert d["risk_free"] == pytest.approx(0.04)  # DGS10 de FRED (falso: 4 %)
    assert d["tax_rate"] == pytest.approx(0.04 / 0.19)
    debt, debt_prev = 200 * G5, 200 * 1.1**4
    assert d["cost_of_debt"] == pytest.approx(0.01 * REVENUE / ((debt + debt_prev) / 2))
    assert (d["years_high"], d["years_fade"], d["terminal_growth"]) == (5, 5, 0.025)
    # Sin DPS reportado: 3 %, limitado a Ke − 1 punto (la beta sintética de DEMO es casi 0).
    ke = capm(0.04, d["beta"], 0.05)
    assert d["ddm_growth"] == pytest.approx(min(0.03, ke - 0.01))
    assert "DGS10" in body["notes"]["risk_free"]
    assert body["notes"]["ddm_growth"].startswith("Sin historia de dividendos")
    assert body["fcf_ttm"] == pytest.approx(0.17 * REVENUE)
    assert body["net_debt"] == pytest.approx(100 * G5)

    price = body["price"]
    rate = wacc(
        equity=price * 10,
        debt=debt,
        cost_of_equity=ke,
        cost_of_debt=d["cost_of_debt"],
        tax_rate=d["tax_rate"],
    )
    expected = dcf(
        DcfAssumptions(
            fcf_base=0.17 * REVENUE,
            growth_high=0.10,
            years_high=5,
            years_fade=5,
            terminal_growth=0.025,
            wacc=rate,
            net_debt=100 * G5,
            shares=10,
        )
    )
    out = body["dcf"]
    assert out["wacc"] == pytest.approx(rate)
    assert out["per_share"]["value"] == pytest.approx(expected.per_share)
    assert out["upside"] == pytest.approx(expected.per_share / price - 1)
    assert len(out["projection"]) == 10
    assert len(out["sensitivity"]["values"]) == 5
    assert out["sensitivity"]["values"][2][2] == pytest.approx(expected.per_share)
    assert {r["key"] for r in out["ranges"]} == {"dcf", "ddm"}
    g = d["ddm_growth"]
    assert out["ddm"]["value"] == pytest.approx(1.0 * (1 + g) / (ke - g))  # DPS TTM = 4 × 0.25


def test_multiplos_graham_y_rangos(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/valuation").json()
    price = body["price"]
    eps = 0.015 * REVENUE

    pe = next(m for m in body["multiples"] if m["key"] == "pe")
    assert pe["current"] == pytest.approx(price / eps)
    assert pe["points_10y"] >= 10
    assert pe["implied_price"] == pytest.approx(pe["median_10y"] * eps)
    assert body["graham"]["value"]["value"] == pytest.approx(math.sqrt(22.5 * eps * 40 * G5))
    keys = {r["key"] for r in body["ranges"]}
    assert {"pe", "graham", "range_52w"} <= keys
    assert [p["fiscal_year"] for p in body["fcf_history"]] == list(range(2019, 2025))


def test_recalculo_con_supuestos(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/valuation").json()
    defaults, base = body["defaults"], body["dcf"]["per_share"]["value"]

    higher = client.post(
        "/api/companies/DEMO/valuation/dcf", json={**defaults, "growth_high": 0.15}
    ).json()
    manual = client.post(
        "/api/companies/DEMO/valuation/dcf", json={**defaults, "wacc_override": 0.12}
    ).json()
    implied = body["dcf"]["implied_growth"]["value"]
    at_price = client.post(
        "/api/companies/DEMO/valuation/dcf", json={**defaults, "growth_high": implied}
    ).json()

    assert higher["per_share"]["value"] > base
    assert manual["wacc"] == 0.12
    assert at_price["per_share"]["value"] == pytest.approx(body["price"], rel=1e-5)
    avg3 = client.post(
        "/api/companies/DEMO/valuation/dcf", json={**defaults, "fcf_base_kind": "avg3"}
    ).json()
    fcf = [0.17 * 440 * 1.1**k for k in (3, 4, 5)]
    assert avg3["fcf_base"] == pytest.approx(sum(fcf) / 3)


def test_errores_del_recalculo(client: TestClient) -> None:
    defaults = client.get("/api/companies/DEMO/valuation").json()["defaults"]

    bad = client.post("/api/companies/DEMO/valuation/dcf", json={**defaults, "growth_high": 5})
    assert bad.status_code == 422
    na = client.post(
        "/api/companies/DEMO/valuation/dcf",
        json={**defaults, "wacc_override": 0.02, "terminal_growth": 0.03},
    ).json()
    assert na["per_share"] == {
        "value": None,
        "na_reason": "el WACC debe ser mayor que el crecimiento terminal",
    }
    assert client.post("/api/companies/ZZZ/valuation/dcf", json=defaults).status_code == 404
    client.get("/api/companies/FRGN/summary")
    assert client.post("/api/companies/FRGN/valuation/dcf", json=defaults).status_code == 409


def test_emisor_20f_sin_valoracion(client: TestClient) -> None:
    body = client.get("/api/companies/FRGN/valuation").json()
    assert body["available"] is False
    assert body["note"] == "No disponibles (reporta 20-F)"


def test_escenarios(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/valuation").json()
    defaults = body["defaults"]

    created = client.post(
        "/api/companies/DEMO/valuation/scenarios",
        json={"name": " Optimista ", "assumptions": {**defaults, "growth_high": 0.15}},
    )
    assert created.status_code == 201
    scenario = created.json()
    assert scenario["name"] == "Optimista"
    assert scenario["price"] == pytest.approx(body["price"])
    assert scenario["per_share"] > body["dcf"]["per_share"]["value"]
    duplicate = client.post(
        "/api/companies/DEMO/valuation/scenarios",
        json={"name": "Optimista", "assumptions": defaults},
    )
    assert duplicate.status_code == 409

    listed = client.get("/api/companies/DEMO/valuation/scenarios").json()
    assert [s["name"] for s in listed] == ["Optimista"]
    assert listed[0]["assumptions"]["growth_high"] == 0.15

    url = f"/api/companies/DEMO/valuation/scenarios/{scenario['id']}"
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404
    assert client.get("/api/companies/DEMO/valuation/scenarios").json() == []


def test_comparables_piden_cargar_los_pares(client: TestClient) -> None:
    before = client.get("/api/companies/DEMO/valuation").json()
    assert before["comparables_note"] == "Sin pares: revisa la pestaña Pares"

    client.get("/api/companies/DEMO/peers")
    client.post("/api/compare/load/OTRO")
    body = client.get("/api/companies/DEMO/valuation").json()

    # OTRO no tiene fundamentales (sin CIK) y los demás no se han cargado.
    assert body["comparables_peers"] == ["OTRO"]
    assert "1 de 3 cargados" in body["comparables_note"]
    assert [c["key"] for c in body["comparables"]] == ["pe", "ev_ebitda", "p_fcf"]
    assert all(c["implied_price"] is None for c in body["comparables"])
    assert not any(r["key"].startswith("peers_") for r in body["ranges"])
