"""API de backtesting (3.3): resultados contra cálculos independientes con los mismos precios."""

from datetime import date, timedelta
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.analytics import backtest as bt
from app.analytics import risk
from app.db.models import Instrument, PriceDaily, RawResponse
from app.services import company_data as cd
from app.services import pit
from app.services.macro import RISK_FREE_SHORT
from app.services.ratios import dps_ttm
from app.services.readers import load_dividends, load_macro, load_prices
from app.services.snapshot import compute_snapshot, fundamental_ratios, load_context
from tests.api.conftest import demo_facts
from tests.normalization.factsbuilder import sec_payload

pytestmark = pytest.mark.db


def run(client: TestClient, **body: Any) -> dict[str, Any]:
    res = client.post("/api/backtests", json=body)
    assert res.status_code == 200, res.text
    return dict(res.json())


def prices(session: Session, symbol: str) -> pd.DataFrame:
    inst = cd.get_instrument(session, symbol)
    assert inst is not None
    return load_prices(session, inst.id)


def test_cruce_de_medias_coincide_con_un_calculo_vectorizado(
    client: TestClient, db_session: Session
) -> None:
    out = run(
        client, kind="sma_cross", ticker="demo", fast=20, slow=60, start="2021-01-04", cost_pct=0
    )

    assert [line["key"] for line in out["lines"]] == ["strategy", "buy_hold", "benchmark"]
    assert out["title"] == "Cruce de la SMA 20 y la SMA 60 en DEMO"
    assert out["start"] == "2021-01-04"
    sessions = pd.DatetimeIndex(out["dates"])
    assert all(len(line["values"]) == len(sessions) for line in out["lines"])
    assert len(out["drawdown"]) == len(sessions)

    demo = prices(db_session, "DEMO")
    adj = demo["adj_close"]
    opens = bt.adjusted_open(demo).reindex(sessions)
    closes = adj.reindex(sessions)
    held = (adj.rolling(20).mean() > adj.rolling(60).mean()).reindex(sessions).astype(float)
    rf = risk.daily_risk_free(load_macro(db_session, RISK_FREE_SHORT), sessions)
    # La señal del cierre de ayer se ejecuta hoy en la apertura; el efectivo rinde el T-bill.
    today = held.shift(1, fill_value=0.0)  # posición durante la sesión
    overnight = today.shift(1, fill_value=0.0)  # la que se tenía desde el cierre anterior
    night = overnight * opens / closes.shift(1) + (1 - overnight) * (1 + rf)
    day = today * closes / opens + (1 - today)
    expected = 10_000 * (night.fillna(1.0) * day).cumprod()
    strategy, hold, spy = out["lines"]
    assert strategy["values"] == pytest.approx(expected.round(4).tolist(), rel=1e-9)
    assert hold["final_value"] == pytest.approx(10_000 * closes.iloc[-1] / opens.iloc[1])
    assert spy["label"] == "SPY"
    stats = out["stats"]
    assert stats["trades"] == len(out["trades"]) > 0
    assert stats["costs"] == 0
    first = out["trades"][0]
    assert first["entry_price"] == pytest.approx(opens.loc[first["entry_date"]])
    assert first["return"] == pytest.approx(first["exit_price"] / first["entry_price"] - 1)


def test_screener_elige_los_mejores_de_cada_trimestre(
    client: TestClient, db_session: Session
) -> None:
    universe = ["AAA", "BBB", "CCC", "DDD"]
    out = run(
        client,
        kind="screen",
        universe="tickers",
        tickers=universe,
        filters=[{"kind": "range", "field": "return_6m", "min": 0}],
        sort={"field": "return_6m", "desc": True},
        max_positions=2,
        frequency="quarter",
        start="2022-01-03",
        end="2023-12-29",
        cost_pct=0.1,
        label="Momentum 6M",
    )

    assert [line["key"] for line in out["lines"]] == ["strategy", "universe", "benchmark"]
    assert out["title"] == "Momentum 6M: rebalanceo trimestral, los 2 primeros, en partes iguales"
    signals = [r["signal"] for r in out["rebalances"]]
    assert signals[:3] == ["2022-01-03", "2022-03-31", "2022-06-30"]
    assert out["rebalances"][0]["executed"] == "2022-01-04"
    adj = {t: prices(db_session, t)["adj_close"] for t in universe}
    for rebalance in out["rebalances"]:
        day = pd.Timestamp(rebalance["signal"])
        six = {t: risk.period_returns(s.loc[:day])["6M"] for t, s in adj.items()}
        best = sorted(((v, t) for t, v in six.items() if v is not None and v >= 0), reverse=True)
        assert [p["ticker"] for p in rebalance["picks"]] == [t for _, t in best[:2]]
        assert [p["value"] for p in rebalance["picks"]] == pytest.approx([v for v, _ in best[:2]])
        assert rebalance["evaluated"] == 4
    assert out["stats"]["costs"] > 0
    assert any("sesgo de supervivencia" in w for w in out["warnings"])
    assert not any("lista de interés" in w for w in out["warnings"])


def demo_with_raw(client: TestClient, session: Session) -> Instrument:
    """DEMO con sus fundamentales y la respuesta cruda de la SEC (la falsa no la guarda)."""
    client.get("/api/companies/DEMO/summary")
    demo = cd.get_instrument(session, "DEMO")
    assert demo is not None
    session.add(
        RawResponse(
            provider="sec_edgar",
            endpoint="companyfacts",
            params={},
            instrument_id=demo.id,
            status=200,
            payload=sec_payload(demo_facts()),
        )
    )
    session.commit()
    return demo


def test_ultimo_estado_reproduce_el_snapshot(client: TestClient, db_session: Session) -> None:
    demo = demo_with_raw(client, db_session)
    pit.refresh(db_session, demo)
    snap = compute_snapshot(db_session, demo, load_context(db_session))
    assert snap is not None
    demo_prices = prices(db_session, "DEMO")
    last = demo_prices.index[-1]

    inputs, state = pit.load_history(db_session, demo.id).inputs_on(last.date() + timedelta(1))
    ratios, zone = fundamental_ratios(
        price=float(demo_prices["close"].iloc[-1]),
        dps=dps_ttm(load_dividends(db_session, demo.id), last),
        inputs=inputs,
        reason="",
        sic="3571",
    )

    assert state is not None
    assert state.filed == date(2025, 2, 4)  # 10-K de 2024
    assert zone == snap["altman_zone"]
    assert len(ratios) > 50
    for key, metric in ratios.items():
        assert metric.value == pytest.approx(snap["values"][key]), key


def test_screener_con_fundamentales_point_in_time(client: TestClient, db_session: Session) -> None:
    demo = demo_with_raw(client, db_session)

    out = run(
        client,
        kind="screen",
        universe="tickers",
        tickers=["DEMO", "AAA"],
        filters=[{"kind": "range", "field": "pe", "min": 0}],
        sort={"field": "pe"},
        frequency="quarter",
        start="2019-07-01",
        end="2021-12-31",
    )

    assert out["pit_computed"] > 0
    rebalances = {r["signal"]: r for r in out["rebalances"]}
    # El primer TTM sale con el 10-K de 2019 (presentado el 4-feb-2020).
    assert rebalances["2019-12-31"]["picks"] == []
    history = pit.load_history(db_session, demo.id)
    close = prices(db_session, "DEMO")["close"]
    for signal in ("2020-03-31", "2021-06-30"):
        (pick,) = rebalances[signal]["picks"]
        inputs, state = history.inputs_on(date.fromisoformat(signal))
        assert inputs is not None
        assert state is not None
        assert pick["ticker"] == "DEMO"
        assert pick["filed"] == state.filed.isoformat() < signal
        eps = inputs.ttm.latest()["eps_diluted"]
        assert pick["value"] == pytest.approx(float(close.loc[:signal].iloc[-1]) / eps)
    assert any(w.startswith("Sin fundamentales") and "AAA" in w for w in out["warnings"])


def test_magic_formula_se_ordena_dentro_del_universo(
    client: TestClient, db_session: Session
) -> None:
    demo_with_raw(client, db_session)

    out = run(
        client,
        kind="screen",
        universe="tickers",
        tickers=["DEMO", "AAA"],
        filters=[{"kind": "range", "field": "magic_formula_rank", "max": 1}],
        sort={"field": "magic_formula_rank"},
        frequency="year",
        start="2019-01-02",
        end="2022-12-30",
    )

    picks = {r["signal"]: r["picks"] for r in out["rebalances"]}
    assert picks["2019-01-02"] == []  # DEMO todavía no tiene un TTM presentado
    for signal in ("2020-12-31", "2021-12-31", "2022-12-30"):
        assert picks[signal] == [{"ticker": "DEMO", "value": 1, "filed": picks[signal][0]["filed"]}]


def test_cruce_de_medias_avisa_historia_corta(client: TestClient) -> None:
    out = run(client, kind="sma_cross", ticker="DEMO", start="2016-01-04", end="2019-12-31")

    assert out["start"] == "2018-01-02"
    assert out["warnings"][:2] == [
        "DEMO tiene precios desde 2018-01-02: el backtest empieza ahí.",
        "La SMA 200 necesita 200 sesiones de historia: las primeras 199 sesiones del backtest "
        "quedan en efectivo.",
    ]
    assert out["trades"][0]["entry_date"] > "2018-10-01"


def test_ticker_que_empieza_a_cotizar_despues(client: TestClient, db_session: Session) -> None:
    filters = [{"kind": "flag", "field": "above_sma200"}]
    body = {"kind": "screen", "universe": "tickers", "tickers": ["AAA", "BBB"], "filters": filters}
    run(client, **body, start="2024-01-02")  # carga los precios
    bbb = cd.get_instrument(db_session, "BBB")
    assert bbb is not None
    db_session.execute(
        delete(PriceDaily).where(
            PriceDaily.instrument_id == bbb.id, PriceDaily.date < date(2021, 3, 1)
        )
    )
    db_session.commit()

    out = run(client, **body, start="2020-01-02", frequency="month")

    assert "Entran cuando empiezan a cotizar: BBB (2021-03-01)." in out["warnings"]
    early = [r for r in out["rebalances"] if r["signal"] < "2021-03-01"]
    assert {r["evaluated"] for r in early} == {1}


def test_lista_de_interes_avisa_el_sesgo_de_seleccion(client: TestClient) -> None:
    for ticker in ("DEMO", "OTRO"):
        assert client.post("/api/watchlist", json={"ticker": ticker}).status_code == 201

    out = run(
        client,
        kind="screen",
        filters=[{"kind": "flag", "field": "above_sma200"}],
        frequency="year",
        start="2020-01-02",
    )

    assert {r["evaluated"] for r in out["rebalances"]} == {2}
    assert any("lista de interés de hoy" in w for w in out["warnings"])


def test_estrategia_que_nunca_entra_lo_dice(client: TestClient) -> None:
    out = run(
        client,
        kind="screen",
        universe="tickers",
        tickers=["AAA"],
        filters=[{"kind": "range", "field": "rsi_14", "max": -1}],
        start="2024-01-02",
    )

    assert out["warnings"][0].startswith("Ningún ticker pasó los filtros")
    assert out["stats"]["trades"] == 0
    assert out["lines"][0]["max_drawdown"] == pytest.approx(0, abs=1e-12)


@pytest.mark.parametrize(
    ("body", "status", "detail"),
    [
        ({"kind": "sma_cross", "ticker": "DEMO", "fast": 50, "slow": 50}, 422, "más corta"),
        ({"kind": "sma_cross", "ticker": "NOEXISTE"}, 404, "NOEXISTE"),
        (
            {"kind": "sma_cross", "ticker": "DEMO", "start": "2025-02-20", "end": "2025-03-03"},
            422,
            "al menos 20",
        ),
        (
            {"kind": "sma_cross", "ticker": "DEMO", "start": "2025-03-03", "end": "2025-01-02"},
            422,
            "anterior al fin",
        ),
        ({"kind": "screen", "universe": "tickers", "tickers": ["AAA"]}, 422, "al menos un filtro"),
        (
            {
                "kind": "screen",
                "universe": "tickers",
                "filters": [{"kind": "flag", "field": "golden_cross"}],
            },
            422,
            "al menos un ticker",
        ),
        (
            {
                "kind": "screen",
                "universe": "tickers",
                "tickers": ["AAA", "B B"],
                "filters": [{"kind": "flag", "field": "golden_cross"}],
            },
            422,
            "Ticker inválido",
        ),
        (
            {
                "kind": "screen",
                "universe": "tickers",
                "tickers": ["AAA"],
                "filters": [{"kind": "range", "field": "inventado", "min": 1}],
            },
            422,
            "campo desconocido",
        ),
        (
            {
                "kind": "screen",
                "universe": "tickers",
                "tickers": ["AAA"],
                "filters": [{"kind": "flag", "field": "golden_cross"}],
                "max_positions": 3,
            },
            422,
            "hace falta un orden",
        ),
        (
            {"kind": "screen", "filters": [{"kind": "flag", "field": "golden_cross"}]},
            422,
            "lista de interés está vacía",
        ),
        (
            {
                "kind": "screen",
                "universe": "tickers",
                "tickers": ["DEMO"],
                "filters": [{"kind": "range", "field": "news_sentiment_7d", "min": 0.2}],
            },
            422,
            "no tiene historia",
        ),
    ],
)
def test_errores_explican_que_corregir(
    client: TestClient, body: dict[str, Any], status: int, detail: str
) -> None:
    res = client.post("/api/backtests", json=body)
    assert res.status_code == status, res.text
    assert detail in res.json()["detail"]
