"""API del portafolio: captura, posiciones, efectivo, dividendos e importación."""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Instrument, PortfolioTransaction, PriceDaily, WatchlistItem
from app.services.portfolio import ETF_SECTOR, tracked_instruments
from tests.api.conftest import NOW, Fakes

pytestmark = pytest.mark.db

HEADER = "fecha,tipo,ticker,cantidad,precio,comision,monto,notas\n"


def close_on(session: Session, symbol: str, day: date) -> float:
    return session.scalars(
        select(PriceDaily.close)
        .join(Instrument, Instrument.id == PriceDaily.instrument_id)
        .where(Instrument.symbol == symbol, PriceDaily.date == day)
    ).one()


def post(client: TestClient, **body: Any) -> dict[str, Any]:
    res = client.post("/api/portfolio/transactions", json=body)
    assert res.status_code == 201, res.text
    return dict(res.json())


def trade(
    client: TestClient, kind: str, day: str, quantity: float, price: float, ticker: str = "DEMO"
) -> dict[str, Any]:
    return post(client, type=kind, date=day, ticker=ticker, quantity=quantity, price=price)


def test_vacio(client: TestClient) -> None:
    body = client.get("/api/portfolio").json()

    assert body["totals"] is None
    assert body["positions"] == []
    assert client.get("/api/portfolio/transactions").json() == []


def test_compra_descarga_precios_y_arma_la_posicion(
    client: TestClient, db_session: Session, fakes: Fakes
) -> None:
    post(client, type="deposit", date="2024-01-02", amount=5000)
    tx = post(
        client,
        type="buy",
        date="2024-01-03",
        ticker=" demo ",
        quantity=10,
        price=100,
        fees=1.5,
        notes="  primera   compra ",
    )

    assert (tx["ticker"], tx["name"], tx["cash"], tx["notes"]) == (
        "DEMO",
        "Demo Corp",
        -1001.5,
        "primera compra",
    )
    assert {s for s, _ in fakes.prices.calls} == {"DEMO", "SPY"}

    body = client.get("/api/portfolio").json()
    (pos,) = body["positions"]
    last = close_on(db_session, "DEMO", NOW.date())
    assert body["as_of"] == "2025-03-03"
    assert body["since"] == "2024-01-02"
    assert pos["sector"] == "Comunicaciones"
    assert pos["value"] == pytest.approx(10 * last)
    assert pos["avg_cost"] == pytest.approx(100.15)
    assert pos["unrealized"] == pytest.approx(10 * last - 1001.5)
    # Dividendos de $0.25 en feb, may, ago y nov de 2024 y feb de 2025.
    assert pos["dividends"] == pytest.approx(5 * 2.5)

    t = body["totals"]
    assert t["cash"] == pytest.approx(5000 - 1001.5 + 12.5)
    assert t["net_contributed"] == 5000
    assert t["gain"] == pytest.approx(pos["total"])
    assert t["value"] == pytest.approx(t["market_value"] + t["cash"])
    assert pos["weight"] == pytest.approx(pos["value"] / t["value"])
    assert t["implicit"] == 0
    assert t["xirr"]["value"] is not None
    assert t["twr_annualized"]["value"] is not None
    previous = close_on(db_session, "DEMO", date(2025, 2, 28))
    assert t["day_change"] == pytest.approx(10 * (last - previous))


def test_compra_sin_deposito_avisa_de_la_aportacion_implicita(client: TestClient) -> None:
    trade(client, "buy", "2025-01-06", 10, 100)

    body = client.get("/api/portfolio").json()
    assert body["totals"]["implicit"] == 1000
    assert any("superaron el efectivo registrado por $1,000.00" in w for w in body["warnings"])
    # Con menos de un año no se anualiza.
    assert body["totals"]["xirr"] == {"value": None, "na_reason": "menos de un año de historia"}

    post(client, type="deposit", date="2025-01-02", amount=1500)
    body = client.get("/api/portfolio").json()
    assert body["totals"]["implicit"] == 0
    assert body["totals"]["deposits"] == 1500


def test_venta_parcial_y_posicion_cerrada(client: TestClient) -> None:
    trade(client, "buy", "2024-03-01", 10, 100)
    trade(client, "buy", "2024-03-01", 2, 400, ticker="SPY")
    sale = trade(client, "sell", "2024-04-01", 4, 120)
    trade(client, "sell", "2024-04-01", 2, 410, ticker="SPY")

    assert sale["realized"] == pytest.approx(80)
    body = client.get("/api/portfolio").json()
    assert [(p["ticker"], p["quantity"]) for p in body["positions"]] == [("DEMO", 6)]
    (closed,) = body["closed"]
    assert (closed["ticker"], closed["sector"]) == ("SPY", ETF_SECTOR)
    assert (closed["realized"], closed["weight"], closed["opened"]) == (20, None, None)
    assert body["totals"]["realized"] == pytest.approx(100)


def test_split_posterior(client: TestClient, fakes: Fakes, db_session: Session) -> None:
    fakes.prices.splits["DEMO"] = [(date(2024, 6, 10), 10.0)]
    trade(client, "buy", "2024-05-01", 1, 1)
    real = close_on(db_session, "DEMO", date(2024, 5, 1))  # ajustado: el de ese día era 10 veces
    (tx,) = client.get("/api/portfolio/transactions").json()
    assert tx["split_factor"] == 10
    assert "sin ajustar por splits" in tx["warning"]

    body = {"type": "buy", "date": "2024-05-01", "ticker": "DEMO", "quantity": 1}
    res = client.put(f"/api/portfolio/transactions/{tx['id']}", json={**body, "price": real * 10})
    assert res.json()["warning"] is None
    (pos,) = client.get("/api/portfolio").json()["positions"]
    assert pos["quantity"] == 10
    assert pos["avg_cost"] == pytest.approx(real, rel=1e-6)


def test_aviso_de_precio_fuera_de_rango(client: TestClient, db_session: Session) -> None:
    trade(client, "buy", "2025-01-06", 1, 5)

    (tx,) = client.get("/api/portfolio/transactions").json()
    assert tx["warning"].startswith("El precio no está en el rango de ese día ($")
    warnings = client.get("/api/portfolio").json()["warnings"]
    assert any(w.startswith("1 transacción tiene un precio fuera del rango") for w in warnings)


def test_aviso_de_precios_atrasados(client: TestClient, db_session: Session) -> None:
    trade(client, "buy", "2025-01-06", 1, 100)
    trade(client, "buy", "2025-01-06", 1, 100, ticker="SPY")
    demo = db_session.scalars(select(Instrument).where(Instrument.symbol == "DEMO")).one()
    db_session.execute(
        delete(PriceDaily).where(
            PriceDaily.instrument_id == demo.id, PriceDaily.date > date(2025, 2, 27)
        )
    )
    db_session.commit()

    body = client.get("/api/portfolio").json()
    assert body["as_of"] == "2025-03-03"
    assert "Precios de un cierre anterior: DEMO (2025-02-27)" in body["warnings"]


@pytest.mark.parametrize(
    ("body", "status", "detail"),
    [
        ({"type": "buy", "date": "2025-01-06", "quantity": 1, "price": 1}, 422, "Falta el ticker"),
        ({"type": "buy", "ticker": "A$B", "quantity": 1, "price": 1}, 422, "Ticker inválido"),
        ({"type": "buy", "ticker": "DEMO", "price": 1}, 422, "Falta la cantidad"),
        ({"type": "buy", "ticker": "DEMO", "quantity": 0, "price": 1}, 422, "mayor que 0"),
        ({"type": "buy", "ticker": "DEMO", "quantity": 1}, 422, "Falta el precio"),
        ({"type": "buy", "ticker": "DEMO", "quantity": 1e15, "price": 1}, 422, "fuera de rango"),
        ({"type": "buy", "ticker": "NOEXISTE", "quantity": 1, "price": 1}, 404, "obtener precios"),
        ({"type": "deposit", "amount": 0}, 422, "El monto debe ser mayor que 0"),
        ({"type": "deposit", "ticker": "DEMO", "amount": 5}, 422, "no lleva ticker"),
        ({"type": "deposit", "date": "2025-03-04", "amount": 5}, 422, "La fecha es futura"),
        ({"type": "deposit", "date": "1950-01-01", "amount": 5}, 422, "anterior a 1962"),
        ({"type": "sell", "ticker": "DEMO", "quantity": 1, "price": 1}, 422, "no tenías ninguna"),
    ],
)
def test_capturas_invalidas(
    client: TestClient, body: dict[str, Any], status: int, detail: str
) -> None:
    res = client.post("/api/portfolio/transactions", json={"date": "2025-01-06", **body})

    assert res.status_code == status
    assert detail in res.json()["detail"]
    assert client.get("/api/portfolio/transactions").json() == []


def test_no_se_puede_dejar_una_venta_descubierta(client: TestClient) -> None:
    first = trade(client, "buy", "2024-03-01", 10, 100)
    trade(client, "sell", "2024-04-01", 8, 120)
    url = f"/api/portfolio/transactions/{first['id']}"

    res = client.delete(url)
    assert res.status_code == 409
    assert "La venta de 8 DEMO del 2024-04-01 excede la posición" in res.json()["detail"]

    body = {"type": "buy", "date": "2024-03-01", "ticker": "DEMO", "quantity": 5, "price": 100}
    res = client.put(url, json=body)
    assert res.status_code == 422
    assert "solo tenías 5" in res.json()["detail"]
    # Tampoco se guarda a medias.
    assert client.get("/api/portfolio").json()["positions"][0]["quantity"] == 2

    assert client.put(url, json={**body, "quantity": 8}).status_code == 200
    assert client.get("/api/portfolio").json()["positions"] == []


def test_borrar_y_transaccion_inexistente(client: TestClient) -> None:
    tx = post(client, type="deposit", date="2025-01-06", amount=10)
    url = f"/api/portfolio/transactions/{tx['id']}"

    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404
    body = {"type": "deposit", "date": "2025-01-06", "amount": 10}
    assert client.put(url, json=body).status_code == 404


def test_dividendo_corregido(client: TestClient) -> None:
    trade(client, "buy", "2025-01-06", 10, 100)  # dividendo del 3-feb-2025: $2.50
    tx = post(client, type="dividend", date="2025-02-03", ticker="DEMO", amount=2.25)

    (pos,) = client.get("/api/portfolio").json()["positions"]
    assert pos["dividends"] == 2.25
    assert tx["cash"] == 2.25
    client.delete(f"/api/portfolio/transactions/{tx['id']}")
    assert client.get("/api/portfolio").json()["positions"][0]["dividends"] == 2.5


# --- Importación -------------------------------------------------------------------------

CSV = (
    HEADER
    + "2024-03-01,compra,DEMO,10,100,1,,\n"
    + "2024-04-01,venta,DEMO,4,120,,,\n"
    + "2024-02-28,deposito,,,,,2000,\n"
)


def test_importar_y_repetir_no_duplica(client: TestClient, db_session: Session) -> None:
    preview = client.post("/api/portfolio/import/preview", json={"csv": CSV}).json()
    assert (preview["new"], preview["errors"], preview["imported"]) == (3, 0, 0)
    assert preview["pending_tickers"] == ["DEMO"]
    assert client.get("/api/portfolio/transactions").json() == []

    done = client.post("/api/portfolio/import", json={"csv": CSV}).json()
    assert (done["imported"], done["pending_tickers"]) == (3, [])
    assert client.get("/api/portfolio").json()["positions"][0]["quantity"] == 6

    again = client.post("/api/portfolio/import", json={"csv": CSV + "2024-05-01,retiro,,,,,5,\n"})
    assert (again.json()["duplicates"], again.json()["imported"]) == (3, 1)
    assert len(db_session.scalars(select(PortfolioTransaction)).all()) == 4


def test_dos_renglones_iguales_son_dos_operaciones(client: TestClient) -> None:
    row = "2024-03-01,compra,DEMO,10,100,,,\n"
    client.post("/api/portfolio/import", json={"csv": HEADER + row})
    res = client.post("/api/portfolio/import", json={"csv": HEADER + row + row}).json()

    assert [r["status"] for r in res["rows"]] == ["duplicate", "new"]
    assert client.get("/api/portfolio").json()["positions"][0]["quantity"] == 20


def test_con_errores_no_se_importa_nada(client: TestClient) -> None:
    text = (
        HEADER
        + "2024-03-01,compra,DEMO,10,100,,,\n"
        + "2024-04-01,venta,DEMO,40,120,,,\n"
        + "2024-04-01,compra,DEMO,,120,,,\n"
        + "2024-04-01,canje,DEMO,1,120,,,\n"
        + "2024-04-01,compra,NOEXISTE,1,120,,,\n"
    )
    res = client.post("/api/portfolio/import", json={"csv": text}).json()

    assert res["imported"] == 0
    assert [r["status"] for r in res["rows"]] == ["new", "new", "error", "error", "new"]
    assert client.get("/api/portfolio/transactions").json() == []

    # Ya sin errores de captura, aparecen los que necesitan los precios del ticker.
    clean = "".join(ln for ln in text.splitlines(True) if "canje" not in ln and ",,120" not in ln)
    res = client.post("/api/portfolio/import", json={"csv": clean}).json()
    assert [r["status"] for r in res["rows"]] == ["new", "error", "error"]
    assert "solo tenías 10" in res["rows"][1]["error"]
    assert "No se pudieron obtener precios de NOEXISTE" in res["rows"][2]["error"]
    assert client.get("/api/portfolio/transactions").json() == []


def test_venta_importada_que_descubre_una_guardada(client: TestClient) -> None:
    trade(client, "buy", "2024-03-01", 10, 100)
    trade(client, "sell", "2024-05-01", 10, 120)
    text = HEADER + "2024-04-01,venta,DEMO,3,110,,,\n"

    (row,) = client.post("/api/portfolio/import/preview", json={"csv": text}).json()["rows"]
    assert row["status"] == "error"
    assert "La venta de 10 DEMO del 2024-05-01" in row["error"]


def test_archivo_invalido(client: TestClient) -> None:
    res = client.post("/api/portfolio/import/preview", json={"csv": "a,b\n1,2\n"})

    assert res.status_code == 422
    assert "Falta la columna fecha y tipo" in res.json()["detail"]


# --- Jobs --------------------------------------------------------------------------------


def test_los_jobs_siguen_la_lista_y_las_posiciones_abiertas(
    client: TestClient, db_session: Session
) -> None:
    trade(client, "buy", "2024-03-01", 10, 100)
    trade(client, "buy", "2024-03-01", 1, 50, ticker="OTRO")
    trade(client, "sell", "2024-04-01", 1, 60, ticker="OTRO")
    frgn = client.post("/api/watchlist", json={"ticker": "FRGN"})
    assert frgn.status_code == 201

    assert [i.symbol for i in tracked_instruments(db_session)] == ["DEMO", "FRGN"]
    # El portafolio no agrega tickers a la lista de interés.
    assert len(db_session.scalars(select(WatchlistItem)).all()) == 1
