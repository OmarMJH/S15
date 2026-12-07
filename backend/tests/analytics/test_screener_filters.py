"""Filtros y orden del screener en Python (los mismos que `frontend/src/lib/screener.ts`)."""

from app.analytics.screener import ScreenItem, matches, sort_items


def item(ticker: str, **values: float | None) -> ScreenItem:
    return ScreenItem(
        ticker=ticker,
        values=values,
        flags={"above_sma200": ticker != "CCC", "golden_cross": None},
        sector="Tecnología" if ticker != "BBB" else "Salud",
        altman_zone="segura" if ticker == "AAA" else None,
        tags=("1", "3") if ticker == "AAA" else (),
    )


def test_rango_incluye_extremos_y_na_no_cumple() -> None:
    flt = {"kind": "range", "field": "pe", "min": 10, "max": 15}
    assert matches(item("AAA", pe=10), flt)
    assert matches(item("AAA", pe=15), flt)
    assert not matches(item("AAA", pe=15.01), flt)
    assert not matches(item("AAA", pe=None), flt)
    assert not matches(item("AAA"), flt)
    assert matches(item("AAA", pe=-3), {"kind": "range", "field": "pe", "max": 15})


def test_senales_y_categorias() -> None:
    assert matches(item("AAA"), {"kind": "flag", "field": "above_sma200"})
    assert not matches(item("CCC"), {"kind": "flag", "field": "above_sma200"})
    assert not matches(item("AAA"), {"kind": "flag", "field": "golden_cross"})  # sin dato
    sector = {"kind": "in", "field": "sector", "values": ["Salud", "Energía"]}
    assert matches(item("BBB"), sector)
    assert not matches(item("AAA"), sector)
    assert matches(item("AAA"), {"kind": "in", "field": "altman_zone", "values": ["segura"]})
    assert not matches(item("BBB"), {"kind": "in", "field": "altman_zone", "values": ["gris"]})
    assert matches(item("AAA"), {"kind": "in", "field": "tags", "values": ["3"]})


def test_orden_con_na_al_final_y_empates_por_ticker() -> None:
    items = [item("DDD", pe=None), item("CCC", pe=12), item("AAA", pe=8), item("BBB", pe=12)]

    assert [i.ticker for i in sort_items(items, "pe")] == ["AAA", "BBB", "CCC", "DDD"]
    assert [i.ticker for i in sort_items(items, "pe", desc=True)] == ["BBB", "CCC", "AAA", "DDD"]
    assert next(i.ticker for i in sort_items(items, "ticker", desc=True)) == "DDD"
