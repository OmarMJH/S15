from datetime import date

import pytest

from app.services.compare import METRICS, Row, apply_stats, peer_median, percentile_rank


def row(ticker: str, **values: float | None) -> Row:
    return Row(
        ticker=ticker,
        name=None,
        type="stock",
        sector=None,
        industry=None,
        as_of=date(2026, 12, 1),
        values={m.key: values.get(m.key) for m in METRICS},
        na={},
    )


def test_percentil_segun_la_direccion() -> None:
    group = [10.0, 20.0, 30.0]
    assert percentile_rank(30.0, group, higher_is_better=True) == 100.0
    assert percentile_rank(30.0, group, higher_is_better=False) == 0.0  # P/E más alto: el peor
    assert percentile_rank(20.0, group, higher_is_better=True) == 50.0
    assert percentile_rank(20.0, [20.0, 20.0, 10.0], higher_is_better=True) == 75.0  # empate
    assert percentile_rank(5.0, [5.0], higher_is_better=True) is None


def test_percentiles_y_puntaje_por_categoria() -> None:
    company = row("A", pe=10.0, ev_ebitda=8.0, gross_margin=0.5, roe=0.3, market_cap=1e9)
    cheap_bad = row("B", pe=5.0, ev_ebitda=4.0, gross_margin=0.2, roe=0.1, market_cap=5e9)
    rows = [company, cheap_bad, row("C", pe=None)]

    apply_stats(rows)

    assert company.percentiles["pe"] == 0.0
    assert company.percentiles["gross_margin"] == 100.0
    assert company.percentiles["market_cap"] is None  # el tamaño no se califica
    assert company.scores["valoracion"] == 0.0
    assert company.scores["rentabilidad"] == 100.0
    assert company.scores["salud"] is None  # menos de 2 métricas
    assert rows[2].percentiles["pe"] is None


def test_mediana_de_los_pares() -> None:
    median = peer_median([row("B", pe=10.0), row("C", pe=20.0), row("D", pe=None)])
    assert median["pe"] == pytest.approx(15.0)
    assert median["roe"] is None
