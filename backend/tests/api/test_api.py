import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import Fakes

pytestmark = pytest.mark.db


def test_busqueda_por_ticker_y_nombre(client: TestClient) -> None:
    by_ticker = client.get("/api/search", params={"q": "demo"}).json()
    by_name = client.get("/api/search", params={"q": "semiconductor"}).json()

    assert [r["ticker"] for r in by_ticker["results"]] == ["DEMO", "DEMOX"]  # exacto primero
    assert by_ticker["warning"] is None
    assert [r["ticker"] for r in by_name["results"]] == ["FRGN"]


def test_busqueda_sin_sec_avisa_y_usa_instrumentos(client: TestClient, fakes: Fakes) -> None:
    fakes.sec.configured = False
    client.get("/api/companies/SPY/summary")

    out = client.get("/api/search", params={"q": "SP"}).json()

    assert "SEC_USER_AGENT" in out["warning"]
    assert [r["ticker"] for r in out["results"]] == ["SPY"]


def test_resumen_de_empresa(client: TestClient) -> None:
    res = client.get("/api/companies/demo/summary")

    assert res.status_code == 200
    body = res.json()
    assert (body["ticker"], body["name"], body["exchange"], body["cik"]) == (
        "DEMO",
        "Demo Corp",
        "Nasdaq",
        1,
    )
    assert body["fundamentals_available"] is True
    assert body["filer_type"] == "10-K"
    assert body["price"]["date"] == "2025-03-03"
    kpis = body["kpis"]
    assert kpis["market_cap"]["value"] == pytest.approx(body["price"]["last"] * 10)
    eps_ttm = 0.015 * sum(x * 1.1**5 for x in (100, 105, 110, 125))
    assert kpis["pe"]["value"] == pytest.approx(body["price"]["last"] / eps_ttm)
    assert kpis["beta"]["value"] is not None
    assert kpis["dividend_yield"]["value"] > 0
    assert len(body["signals"]["rows"]) == 7
    assert sum(body["signals"]["counts"].values()) == 7
    assert body["range_52w"]["high"] >= body["price"]["last"] >= body["range_52w"]["low"]
    assert {s["dataset"] for s in body["sources"]} == {"prices", "fundamentals"}
    assert body["warnings"] == []


def test_segunda_consulta_usa_la_cache(client: TestClient, fakes: Fakes) -> None:
    client.get("/api/companies/DEMO/summary")
    calls, facts_calls = len(fakes.prices.calls), fakes.sec.facts_calls

    client.get("/api/companies/DEMO/summary")

    assert len(fakes.prices.calls) == calls
    assert fakes.sec.facts_calls == facts_calls


def test_proveedor_caido_responde_con_lo_guardado(client: TestClient, fakes: Fakes) -> None:
    client.get("/api/companies/DEMO/summary")
    fakes.advance(days=3)
    fakes.prices.fail = True

    body = client.get("/api/companies/DEMO/summary").json()

    assert body["price"]["date"] == "2025-03-03"
    assert any("Precios sin actualizar desde 2025-03-03" in w for w in body["warnings"])


def test_etf_no_tiene_fundamentales(client: TestClient) -> None:
    body = client.get("/api/companies/SPY/summary").json()

    assert body["type"] == "etf"
    assert body["fundamentals_available"] is False
    assert body["fundamentals_note"] == "Los ETF no tienen estados financieros"
    assert body["kpis"]["pe"]["value"] is None


def test_emisor_20f(client: TestClient) -> None:
    summary = client.get("/api/companies/FRGN/summary").json()
    financials = client.get("/api/companies/FRGN/financials").json()
    risk = client.get("/api/companies/FRGN/risk")

    assert summary["fundamentals_note"] == "No disponibles (reporta 20-F)"
    assert summary["kpis"]["pe"]["na_reason"] == "No disponibles (reporta 20-F)"
    assert financials["available"] is False
    assert risk.status_code == 200  # precio y riesgo funcionan normal


def test_ticker_sin_precios_es_404(client: TestClient) -> None:
    res = client.get("/api/companies/NOEXISTE/summary")
    assert res.status_code == 404
    assert "NOEXISTE" in res.json()["detail"]


def test_ticker_invalido_es_422(client: TestClient) -> None:
    assert client.get("/api/companies/A$B/summary").status_code == 422


def test_precios_con_indicadores(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/prices", params={"range": "1A"}).json()

    bars = body["bars"]
    assert 245 <= len(bars) <= 262
    assert set(body["indicators"]) == {
        "sma_50",
        "sma_200",
        "rsi_14",
        "macd",
        "macd_signal",
        "macd_hist",
    }
    assert all(len(v) == len(bars) for v in body["indicators"].values())
    assert body["indicators"]["sma_200"][0] is not None  # calentamiento con la historia previa
    assert body["adjusted"] is True


def test_precios_semanales_y_rangos(client: TestClient) -> None:
    weekly = client.get(
        "/api/companies/DEMO/prices", params={"range": "5A", "interval": "W"}
    ).json()
    ytd = client.get("/api/companies/DEMO/prices", params={"range": "YTD", "indicators": []}).json()

    assert 255 <= len(weekly["bars"]) <= 265
    assert weekly["bars"][-1]["date"] == "2025-03-03"
    assert ytd["bars"][0]["date"].startswith("2025-01")


def test_indicador_desconocido_es_422(client: TestClient) -> None:
    res = client.get("/api/companies/DEMO/prices", params={"indicators": ["magia"]})
    assert res.status_code == 422


@pytest.mark.parametrize(
    ("period", "first_label", "count"),
    [("annual", "FY2019", 6), ("quarterly", "Q1 FY2020", 20), ("ttm", "TTM Q1 FY2022", 12)],
)
def test_estados_financieros(client: TestClient, period: str, first_label: str, count: int) -> None:
    body = client.get("/api/companies/DEMO/financials", params={"period": period}).json()

    assert body["available"] is True
    assert len(body["periods"]) == count
    assert body["periods"][0]["label"] == first_label
    income = next(s for s in body["statements"] if s["key"] == "income")
    revenue = next(r for r in income["rows"] if r["concept"] == "revenue")
    assert len(revenue["values"]) == count
    concepts = {r["concept"] for s in body["statements"] for r in s["rows"]}
    assert {"revenue", "gross_profit", "ebitda", "total_assets", "fcf", "total_debt"} <= concepts


def test_financieros_anuales_cuadran(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/financials", params={"period": "annual"}).json()
    income = next(s for s in body["statements"] if s["key"] == "income")
    revenue = next(r for r in income["rows"] if r["concept"] == "revenue")
    gross = next(r for r in income["rows"] if r["concept"] == "gross_profit")

    assert revenue["values"][-1] == pytest.approx(440 * 1.1**5)
    assert gross["values"][-1] == pytest.approx(0.4 * 440 * 1.1**5)
    assert gross["derived"][-1] is True


def test_ratios(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/ratios").json()

    assert body["available"] is True
    assert body["financial_company"] is False
    groups = {g["key"]: {m["key"]: m for m in g["metrics"]} for g in body["groups"]}
    assert set(groups) == {
        "valoracion",
        "rentabilidad",
        "crecimiento",
        "liquidez",
        "solvencia",
        "eficiencia",
        "accionista",
    }
    assert groups["rentabilidad"]["gross_margin"]["value"] == pytest.approx(0.4)
    assert groups["rentabilidad"]["net_margin"]["value"] == pytest.approx(0.15)
    assert groups["crecimiento"]["revenue_growth"]["value"] == pytest.approx(0.1)
    assert groups["crecimiento"]["revenue_cagr_3y"]["value"] == pytest.approx(0.1)
    assert groups["crecimiento"]["revenue_cagr_10y"]["na_reason"] == "historia insuficiente"
    assert groups["liquidez"]["current_ratio"]["value"] == pytest.approx(1.5)
    pe = groups["valoracion"]["pe"]
    assert pe["value"] > 0
    assert len(pe["history"]) >= 10
    assert pe["percentile"] is not None
    assert groups["valoracion"]["peg"]["na_reason"] == "requiere estimados de analistas (fase 2)"
    assert len(groups["rentabilidad"]["roe"]["history"]) >= 5
    # Dependen del market cap aunque estén en otro grupo: se calculan al precio del día.
    buyback = groups["accionista"]["buyback_yield"]
    assert buyback["value"] > 0
    assert len(buyback["history"]) >= 10
    assert groups["accionista"]["shareholder_yield"]["value"] == pytest.approx(
        groups["valoracion"]["dividend_yield"]["value"] + buyback["value"]
    )


def test_riesgo(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/risk").json()

    kpis = body["kpis"]
    for key in (
        "volatility",
        "beta",
        "sharpe",
        "sortino",
        "var_95",
        "cvar_95",
        "correlation",
        "cagr_5y",
    ):
        assert kpis[key]["value"] is not None, key
    assert kpis["cagr_10y"]["na_reason"] == "historia insuficiente"
    assert body["risk_free_note"] is None
    assert body["benchmark"] == "SPY"
    cumulative = body["cumulative"]
    assert len(cumulative["dates"]) == len(cumulative["ticker"]) == len(cumulative["benchmark"])
    assert cumulative["ticker"][0] == pytest.approx(100.0)
    assert body["max_drawdown"]["value"] < 0
    assert sum(b["count"] for b in body["histogram"]) == 252
    assert len(body["monthly"]) >= 5
    assert all(len(row["months"]) == 12 for row in body["monthly"])
    assert set(body["period_returns"]) == {"price", "total", "benchmark"}
    assert len(body["rolling"]["dates"]) == len(body["rolling"]["volatility_63"])


def test_riesgo_sin_tasa_libre(client: TestClient, fakes: Fakes) -> None:
    from app.providers.base import NotConfigured

    def no_key(series_id: str, start: object = None) -> None:
        raise NotConfigured("fred", "falta FRED_API_KEY en .env")

    fakes.macro.get_series = no_key  # type: ignore[assignment,method-assign]

    body = client.get("/api/companies/DEMO/risk").json()

    assert "R_f = 0" in body["risk_free_note"]
    assert any("FRED_API_KEY" in w for w in body["warnings"])
    assert body["kpis"]["sharpe"]["value"] is not None


def test_estado_de_datos(client: TestClient) -> None:
    from app.core.config import Settings, get_settings

    # Sin depender del .env local: SEC configurada; FRED y Finnhub sin key.
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        database_url="postgresql+psycopg://u:p@h/d",
        sec_user_agent="Prueba prueba@example.com",
        fred_api_key=None,
        finnhub_api_key=None,
    )
    client.app.dependency_overrides[get_settings] = lambda: settings  # type: ignore[attr-defined]
    client.get("/api/companies/DEMO/summary")

    body = client.get("/api/data-status").json()

    providers = {p["name"]: p for p in body["providers"]}
    assert providers["yfinance"]["configured"] is True
    assert providers["finnhub"]["configured"] is False
    assert providers["finnhub"]["note"] == "falta FINNHUB_API_KEY"
    assert providers["alpaca"]["note"] == "adaptador pendiente (respaldo de precios)"
    datasets = {(d["ticker"], d["dataset"]) for d in body["datasets"]}
    assert ("DEMO", "prices") in datasets
    assert ("DEMO", "fundamentals") in datasets
    assert (None, "ticker_catalog") in datasets


def test_openapi_documenta_los_endpoints(client: TestClient) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]
    for path in (
        "/api/search",
        "/api/companies/{ticker}/summary",
        "/api/companies/{ticker}/prices",
        "/api/companies/{ticker}/financials",
        "/api/companies/{ticker}/ratios",
        "/api/companies/{ticker}/risk",
        "/api/data-status",
    ):
        assert path in paths, path


def test_sin_sec_y_luego_configurada(client: TestClient, fakes: Fakes) -> None:
    fakes.sec.configured = False
    before = client.get("/api/companies/DEMO/summary").json()

    assert before["fundamentals_available"] is False
    assert before["fundamentals_note"] == "No disponibles: falta SEC_USER_AGENT en .env"
    assert before["price"] is not None  # precios y técnico funcionan sin la SEC

    fakes.sec.configured = True
    after = client.get("/api/companies/DEMO/summary").json()

    assert after["cik"] == 1
    assert after["fundamentals_available"] is True


def test_precios_sin_indicadores(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO/prices?range=1M&indicators=").json()
    assert body["indicators"] == {}
    assert len(body["bars"]) > 15
