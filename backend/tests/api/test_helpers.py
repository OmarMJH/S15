import pytest

from app.api.companies import _histogram, _percentile, _period_label


def test_percentil_contra_la_propia_historia() -> None:
    assert _percentile(5.0, [1.0, 2.0, 5.0, 8.0]) == pytest.approx(75.0)
    assert _percentile(None, [1.0, 2.0, 3.0]) is None
    assert _percentile(1.0, [1.0, None]) is None  # menos de 3 puntos


def test_percentil_tolera_ruido_de_punto_flotante() -> None:
    # Una serie constante con ruido de redondeo debe dar 100, no un percentil arbitrario.
    history = [0.4, 0.4000000000000001, 0.39999999999999997, 0.4000000000000001]
    assert _percentile(0.39999999999999997, history) == pytest.approx(100.0)


def test_histograma_en_bandas_de_medio_punto() -> None:
    import pandas as pd

    bins = _histogram(pd.Series([-0.012, -0.001, 0.0, 0.004, 0.0049]))
    assert sum(b.count for b in bins) == 5
    assert all(round(b.end - b.start, 6) == 0.005 for b in bins)
    assert _histogram(pd.Series(dtype=float)) == []


def test_etiquetas_de_periodo() -> None:
    assert _period_label("annual", 2024, None) == "FY2024"
    assert _period_label("quarterly", 2024, 3) == "Q3 FY2024"
    assert _period_label("ttm", 2025, 1) == "TTM Q1 FY2025"
