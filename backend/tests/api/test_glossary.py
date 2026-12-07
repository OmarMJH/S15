"""Glosario: cada dato que muestra la ficha tiene su entrada, con el mapa XBRL vigente."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.companies import INDICATORS
from app.api.glossary import load_glossary
from app.api.labels import LIST_FIELD_GROUPS, LIST_FLAGS, RATIO_GROUPS, STATEMENTS
from app.api.schemas import GlossaryOut
from app.normalization.xbrl import load_concepts

# Indicadores que la API calcula pero la gráfica todavía no dibuja.
NOT_SHOWN = {"rvol_20"}


def covered(glossary: GlossaryOut) -> set[str]:
    return {key for s in glossary.sections for e in s.entries for key in e.keys}


def test_cubre_ratios_partidas_e_indicadores() -> None:
    keys = covered(load_glossary())

    ratios = {key for _, _, items in RATIO_GROUPS for key, _, _ in items}
    concepts = {concept for rows in STATEMENTS.values() for concept, _, _ in rows}
    indicators = set(INDICATORS) - NOT_SHOWN
    assert ratios - keys == set()
    assert concepts - keys == set()
    assert indicators - keys == set()


def test_cubre_los_campos_de_la_lista() -> None:
    keys = covered(load_glossary())

    fields = {key for _, _, items in LIST_FIELD_GROUPS for key, _, _ in items}
    flags = {key for key, _ in LIST_FLAGS}
    assert fields - keys == set()
    assert flags - keys == set()
    assert "sector" in keys


# Datos de la pestaña Valoración que enlazan al glosario.
VALUATION_KEYS = {
    "dcf_per_share",
    "upside",
    "margin_of_safety",
    "implied_growth",
    "wacc",
    "cost_of_equity",
    "cost_of_debt",
    "terminal_growth",
    "growth_high",
    "fcf_base",
    "risk_free",
    "equity_risk_premium",
    "tax_rate",
    "ddm_growth",
    "graham_number",
    "ddm",
    "multiples",
    "football_field",
    "sensitivity",
    "scenarios",
}


def test_cubre_la_valoracion() -> None:
    assert VALUATION_KEYS - covered(load_glossary()) == set()


# Datos del portafolio que enlazan al glosario.
PORTFOLIO_KEYS = {
    "portfolio_value",
    "portfolio_cash",
    "portfolio_gain",
    "portfolio_dividends",
    "avg_cost",
    "weight",
    "unrealized",
    "realized",
    "twr",
    "xirr",
    "allocation",
    "position_correlation",
    "projected_dividends",
    "yield_on_cost",
    "dividend_yield",
}


def test_cubre_el_portafolio() -> None:
    assert PORTFOLIO_KEYS - covered(load_glossary()) == set()


# Tipos de alerta y la explicación general de la vista Alertas.
ALERT_KEYS = {
    "alerts",
    "alert_price",
    "alert_sma_cross",
    "alert_rsi",
    "alert_score",
    "alert_earnings",
}


def test_cubre_las_alertas() -> None:
    assert ALERT_KEYS - covered(load_glossary()) == set()


# Datos de la vista Backtesting que enlazan al glosario.
BACKTEST_KEYS = {
    "backtesting",
    "backtest_sma",
    "backtest_screen",
    "point_in_time",
    "backtest_cost",
    "backtest_universe",
    "total_return",
    "final_value",
    "win_rate",
    "average_trade",
    "exposure",
    "average_invested",
    "survivorship_bias",
    "cagr_1y",
    "volatility",
    "sharpe",
    "max_drawdown",
}


def test_cubre_el_backtesting() -> None:
    assert BACKTEST_KEYS - covered(load_glossary()) == set()


def test_partidas_reportadas_traen_sus_tags_xbrl() -> None:
    glossary = load_glossary()
    entries = {key: e for s in glossary.sections for e in s.entries for key in e.keys}
    concepts = load_concepts()

    assert entries["revenue"].xbrl_tags[0] == "Revenues"
    assert entries["revenue"].xbrl_tags == list(concepts["revenue"].tags)
    assert entries["short_term_debt"].xbrl_sum_of == list(concepts["short_term_debt"].sum_of)
    assert entries["fcf"].xbrl_tags == []  # derivado
    assert entries["fcf"].formula == "Flujo operativo − CapEx"


def test_ids_son_anclas_validas_y_unicas() -> None:
    ids = [e.id for s in load_glossary().sections for e in s.entries]

    assert len(ids) == len(set(ids))
    assert all(i == i.lower() and " " not in i for i in ids)


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "glossary.yaml"
    path.write_text(body, encoding="utf-8")
    return path


ENTRY = "      - {{id: {id}, term: T, summary: S, keys: [{key}]{extra}}}\n"
SECTION = "sections:\n  - key: s\n    label: S\n    where: [Ratios]\n    entries:\n"


@pytest.mark.parametrize(
    ("entries", "error"),
    [
        (
            ENTRY.format(id="a", key="pe", extra="") + ENTRY.format(id="a", key="pb", extra=""),
            "id repetido 'a'",
        ),
        (
            ENTRY.format(id="a", key="pe", extra="") + ENTRY.format(id="b", key="pe", extra=""),
            "la clave 'pe' está en 'a' y en 'b'",
        ),
        (ENTRY.format(id="a", key="pe", extra=", concept: nada"), "concepto desconocido 'nada'"),
    ],
)
def test_rechaza_glosario_inconsistente(tmp_path: Path, entries: str, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        load_glossary.__wrapped__(_write(tmp_path, SECTION + entries))


def test_rechaza_ancla_invalida(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="pattern"):
        load_glossary.__wrapped__(
            _write(tmp_path, SECTION + ENTRY.format(id="P/E", key="pe", extra=""))
        )


@pytest.mark.db
def test_endpoint_y_kpis_de_la_ficha(client: TestClient) -> None:
    body = client.get("/api/glossary").json()
    keys = {key for s in body["sections"] for e in s["entries"] for key in e["keys"]}

    assert body["sections"][0]["key"] == "convenciones"
    summary = client.get("/api/companies/DEMO/summary").json()
    risk = client.get("/api/companies/DEMO/risk").json()
    assert set(summary["kpis"]) - keys == set()
    assert set(risk["kpis"]) - keys == set()
    assert "max_drawdown" in keys
