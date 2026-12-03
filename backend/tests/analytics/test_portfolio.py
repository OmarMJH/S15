"""Motor del portafolio: costo promedio, splits, dividendos, efectivo y rendimiento."""

from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from app.analytics import portfolio as pf
from app.analytics.portfolio import Transaction

D = Decimal
JAN = date(2025, 1, 2)


def buy(
    id_: int, day: date, qty: str, price: str, fees: str = "0", symbol: str = "AAA"
) -> Transaction:
    return Transaction(id_, "buy", day, symbol, D(qty), D(price), D(fees))


def sell(
    id_: int, day: date, qty: str, price: str, fees: str = "0", symbol: str = "AAA"
) -> Transaction:
    return Transaction(id_, "sell", day, symbol, D(qty), D(price), D(fees))


def cash(id_: int, kind: pf.TransactionType, day: date, amount: str) -> Transaction:
    return Transaction(id_, kind, day, amount=D(amount))


def dividend(id_: int, day: date, amount: str, symbol: str = "AAA") -> Transaction:
    return Transaction(id_, "dividend", day, symbol, amount=D(amount))


def closes(values: dict[str, dict[str, float]]) -> pd.DataFrame:
    frame = pd.DataFrame(values)
    frame.index = pd.DatetimeIndex(frame.index)
    return frame.sort_index()


# --- Posiciones --------------------------------------------------------------------------


def test_costo_promedio_con_comisiones() -> None:
    ledger = pf.replay(
        [
            buy(1, JAN, "10", "100", "5"),
            buy(2, date(2025, 1, 10), "10", "120", "5"),
            sell(3, date(2025, 2, 3), "5", "150", "2"),
        ],
        {},
        {},
    )
    pos = ledger.positions["AAA"]

    # Costo: 1005 + 1205 = 2210 → 110.50 por acción. Venta: 750 − 2 − 5 × 110.50 = 195.50.
    assert pos.quantity == 15
    assert pos.avg_cost == D("110.5")
    assert pos.cost == D("1657.5")
    assert pos.realized == D("195.5")
    assert ledger.realized == {3: D("195.5")}
    assert pos.opened == JAN
    assert [m.cash for m in ledger.moves] == [D("-1005"), D("-1205"), D("748")]


def test_cerrar_y_reabrir_empieza_un_costo_nuevo() -> None:
    ledger = pf.replay(
        [
            buy(1, JAN, "10", "100"),
            sell(2, date(2025, 2, 3), "10", "90"),
            buy(3, date(2025, 3, 3), "4", "80"),
        ],
        {},
        {},
    )
    pos = ledger.positions["AAA"]

    assert (pos.quantity, pos.cost, pos.realized) == (4, 320, -100)
    assert pos.opened == date(2025, 3, 3)


def test_split_ajusta_cantidad_y_costo_por_accion() -> None:
    """Como NVDA: 10 acciones a $900 antes del split 10:1 son 100 acciones a $90."""
    splits = {"AAA": [(date(2024, 6, 10), D(10))]}
    ledger = pf.replay(
        [
            buy(1, date(2024, 5, 1), "10", "900"),
            buy(2, date(2024, 6, 10), "100", "110"),  # el día del split ya es ajustado
            sell(3, date(2024, 7, 1), "50", "130"),
        ],
        splits,
        {},
    )
    pos = ledger.positions["AAA"]

    assert pos.quantity == 150
    assert pos.avg_cost == 100  # (9000 + 11000) / 200
    assert pos.realized == 1500
    assert [m.quantity for m in ledger.moves] == [100, 100, -50]
    assert ledger.moves[0].price == 90
    assert ledger.oversells == []


def test_split_inverso_inexacto_no_deja_residuo() -> None:
    splits = {"AAA": [(date(2024, 6, 10), D("0.333333"))]}
    ledger = pf.replay(
        [buy(1, JAN.replace(year=2024), "300", "10"), sell(2, date(2024, 7, 1), "100", "33")],
        splits,
        {},
    )

    assert ledger.oversells == []
    assert ledger.positions["AAA"].quantity == 0
    assert ledger.positions["AAA"].cost == 0
    assert ledger.positions["AAA"].realized == 300


def test_vender_de_mas_se_reporta_en_acciones_de_esa_fecha() -> None:
    splits = {"AAA": [(date(2024, 6, 10), D(10))]}
    ledger = pf.replay(
        [buy(1, date(2024, 1, 2), "5", "900"), sell(2, date(2024, 5, 1), "8", "950")], splits, {}
    )

    (issue,) = ledger.oversells
    assert (issue.transaction_id, issue.requested, issue.held) == (2, 8, 5)
    assert ledger.positions["AAA"].quantity == 0  # nunca queda en negativo


def test_compras_del_dia_van_antes_que_las_ventas() -> None:
    """Un CSV del más reciente al más antiguo trae la venta antes que la compra del mismo día."""
    ledger = pf.replay([sell(1, JAN, "10", "101"), buy(2, JAN, "10", "100")], {}, {})

    assert ledger.oversells == []
    assert ledger.positions["AAA"].realized == 10


# --- Dividendos --------------------------------------------------------------------------

DIVS = {
    "AAA": [
        (date(2025, 1, 2), D("0.50")),
        (date(2025, 2, 10), D("0.50")),
        (date(2025, 5, 12), D("0.333")),
    ]
}


def test_dividendos_calculados_con_las_acciones_previas_a_la_fecha_ex() -> None:
    ledger = pf.replay(
        [
            buy(1, JAN, "10", "100"),  # compra el día ex: no cobra ese dividendo
            buy(2, date(2025, 2, 10), "90", "100"),  # tampoco cuenta para el de ese día
            sell(3, date(2025, 5, 12), "100", "100"),  # vende el día ex: sí lo cobra
        ],
        {},
        DIVS,
    )

    assert [(d.date, d.shares, d.amount) for d in ledger.dividends] == [
        (date(2025, 2, 10), 10, D("5.00")),
        (date(2025, 5, 12), 100, D("33.30")),
    ]
    assert ledger.positions["AAA"].dividends == D("38.30")


def test_dividendo_por_accion_ajustado_por_split() -> None:
    """El historial guarda el dividendo por acción de hoy: 10 acciones previas a un 10:1 cobran
    100 × 0.004, lo mismo que 10 × 0.04."""
    ledger = pf.replay(
        [buy(1, date(2024, 1, 2), "10", "480")],
        {"AAA": [(date(2024, 6, 10), D(10))]},
        {"AAA": [(date(2024, 3, 5), D("0.004"))]},
    )

    assert ledger.dividends[0].amount == D("0.40")


def test_dividendo_capturado_reemplaza_al_calculado() -> None:
    trades = [buy(1, JAN, "10", "100")]
    exact = pf.replay([*trades, dividend(2, date(2025, 2, 10), "4.50")], {}, DIVS)
    # Con la fecha de pago (21 días después) corresponde a la última fecha ex.
    paid = pf.replay([*trades, dividend(2, date(2025, 3, 3), "4.50")], {}, DIVS)

    for ledger in (exact, paid):
        first, second = ledger.dividends
        assert (first.date, first.calculated, first.amount) == (
            date(2025, 2, 10),
            D("5.00"),
            D("4.50"),
        )
        assert first.transaction_id == 2
        assert (second.amount, second.transaction_id) == (D("3.33"), None)


def test_dividendo_sin_fecha_ex_conocida_se_suma() -> None:
    ledger = pf.replay([buy(1, JAN, "10", "100"), dividend(2, date(2025, 12, 1), "7")], {}, DIVS)

    extra = ledger.dividends[-1]
    assert (extra.date, extra.amount, extra.calculated) == (date(2025, 12, 1), 7, None)
    assert ledger.positions["AAA"].dividends == D("5.00") + D("3.33") + 7


def test_dos_capturas_seguidas_no_reemplazan_el_mismo_dividendo() -> None:
    monthly = {"AAA": [(date(2025, 2, 3), D("1")), (date(2025, 3, 3), D("1"))]}
    ledger = pf.replay(
        [
            buy(1, JAN, "10", "100"),
            dividend(2, date(2025, 2, 14), "9"),
            dividend(3, date(2025, 3, 14), "8"),
        ],
        {},
        monthly,
    )

    assert [(d.date, d.amount) for d in ledger.dividends] == [
        (date(2025, 2, 3), 9),
        (date(2025, 3, 3), 8),
    ]


# --- Serie diaria y rendimiento ----------------------------------------------------------

DAYS = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
PRICES = closes({"AAA": dict(zip(DAYS, [102.0, 110.0, 99.0, 108.9], strict=True))})
CALENDAR = pd.DatetimeIndex(["2024-12-31", *DAYS])


def test_rendimiento_no_depende_de_las_aportaciones() -> None:
    ledger = pf.replay(
        [
            cash(1, "deposit", JAN, "1000"),
            buy(2, JAN, "10", "100"),
            cash(3, "deposit", date(2025, 1, 6), "9900"),
            buy(4, date(2025, 1, 6), "100", "99"),
            cash(5, "withdrawal", date(2025, 1, 7), "500"),
            sell(6, date(2025, 1, 7), "5", "108.9"),
        ],
        {},
        {},
    )
    h = pf.build_history(ledger, PRICES, CALENDAR)

    assert h["value"].tolist() == pytest.approx([1020, 1100, 10890, 110 * 108.9 - 500])
    # Día 1: 100 → 102; después, el cambio del precio aunque entre o salga dinero.
    assert h["ret"].tolist() == pytest.approx(
        [0.02, 110 / 102 - 1, (990 + 9900) / (1100 + 9900) - 1, 0.10]
    )
    assert h["implicit"].sum() == 0

    index = pf.twr_index(h, CALENDAR)
    assert index.index[0] == pd.Timestamp("2024-12-31")
    assert index.iloc[0] == 100
    assert index.iloc[-1] == pytest.approx(100 * 1.02 * (110 / 102) * 0.99 * 1.10)


def test_compra_sin_efectivo_cuenta_como_aportacion_implicita() -> None:
    ledger = pf.replay(
        [
            buy(1, JAN, "10", "100", "1"),
            sell(2, date(2025, 1, 3), "5", "110"),  # deja 550 en efectivo
            buy(3, date(2025, 1, 6), "8", "99"),  # 792: faltan 242
        ],
        {},
        {},
    )
    h = pf.build_history(ledger, PRICES, CALENDAR)

    assert h["implicit"].tolist() == pytest.approx([1001, 0, 242, 0])
    assert h["cash"].tolist() == pytest.approx([0, 550, 0, 0])
    assert h["contributions"].equals(h["implicit"].rename("contributions"))


def test_ganancia_total_cuadra_con_sus_partes() -> None:
    """Valor final − aportado neto = no realizada + realizada + dividendos."""
    ledger = pf.replay(
        [
            cash(1, "deposit", JAN, "500"),
            buy(2, JAN, "10", "100", "1.5"),
            sell(3, date(2025, 1, 6), "4", "101", "2"),
            cash(4, "withdrawal", date(2025, 1, 6), "300"),
            buy(5, date(2025, 1, 7), "3", "107.25", "0.35"),
        ],
        {},
        {"AAA": [(date(2025, 1, 6), D("0.25"))]},
    )
    h = pf.build_history(ledger, PRICES, CALENDAR)
    pos = ledger.positions["AAA"]

    net = h["contributions"].sum() - h["withdrawals"].sum()
    unrealized = float(pos.quantity) * 108.9 - float(pos.cost)
    parts = unrealized + float(pos.realized) + float(pos.dividends)
    assert pos.dividends == D("2.50")
    assert h["value"].iloc[-1] - net == pytest.approx(parts, abs=1e-9)


def test_fin_de_semana_y_operacion_posterior_al_ultimo_cierre() -> None:
    ledger = pf.replay(
        [
            cash(1, "deposit", date(2025, 1, 4), "5000"),  # sábado → lunes 6
            buy(2, date(2025, 1, 6), "10", "99"),
            buy(3, date(2025, 1, 8), "10", "110"),  # aún sin cierre: usa el último conocido
        ],
        {},
        {},
    )
    h = pf.build_history(ledger, PRICES, CALENDAR)

    assert [str(d.date()) for d in h.index] == ["2025-01-06", "2025-01-07", "2025-01-08"]
    assert h["contributions"].tolist() == [5000, 0, 0]
    assert h["market"].iloc[-1] == pytest.approx(20 * 108.9)


def test_sin_cierres_usa_el_precio_de_la_operacion() -> None:
    ledger = pf.replay(
        [
            buy(1, JAN, "10", "50", symbol="BBB"),
            sell(2, date(2025, 1, 6), "10", "60", symbol="BBB"),
        ],
        {},
        {},
    )
    h = pf.build_history(ledger, PRICES, CALENDAR)

    assert h["value"].tolist() == pytest.approx([500, 500, 600, 600])


def test_retirar_todo_deja_el_rendimiento_sin_definir() -> None:
    ledger = pf.replay(
        [
            buy(1, JAN, "10", "100"),
            sell(2, date(2025, 1, 3), "10", "110"),
            cash(3, "withdrawal", date(2025, 1, 3), "1100"),
        ],
        {},
        {},
    )
    h = pf.build_history(ledger, PRICES, CALENDAR)

    assert h["value"].tolist() == pytest.approx([1020, 0, 0, 0])
    assert h["ret"].iloc[1] == pytest.approx(1100 / 1020 - 1)
    assert h["ret"].iloc[2:].isna().all()
    assert pf.twr_index(h, CALENDAR).iloc[-1] == pytest.approx(110)


def test_portafolio_vacio() -> None:
    h = pf.build_history(pf.replay([], {}, {}), PRICES, CALENDAR)

    assert h.empty
    assert pf.twr_index(h, CALENDAR).empty
    assert pf.history_flows(h) == []


def test_solo_efectivo_sin_precios_guardados() -> None:
    ledger = pf.replay([cash(1, "deposit", JAN, "100")], {}, {})
    h = pf.build_history(ledger, pd.DataFrame(index=pd.DatetimeIndex([])), pd.DatetimeIndex([]))

    assert h["value"].tolist() == [100]
    assert h["ret"].tolist() == [0]
    assert pf.twr_index(h, pd.DatetimeIndex([])).tolist() == [100, 100]


# --- TIR ---------------------------------------------------------------------------------


def test_xirr_coincide_con_el_calculo_a_mano() -> None:
    # 1000 a un año al 10 %.
    assert pf.xirr([(date(2023, 1, 1), -1000), (date(2024, 1, 1), 1100)]) == pytest.approx(0.10)
    # Ejemplo de la documentación de XIRR de Excel: 37.336 %.
    flows = [
        (date(2008, 1, 1), -10000.0),
        (date(2008, 3, 1), 2750.0),
        (date(2008, 10, 30), 4250.0),
        (date(2009, 2, 15), 3250.0),
        (date(2009, 4, 1), 2750.0),
    ]
    assert pf.xirr(flows) == pytest.approx(0.373362535, abs=1e-7)


@pytest.mark.parametrize(
    "flows",
    [[], [(JAN, -100.0)], [(JAN, 100.0)], [(JAN, -100.0), (date(2026, 1, 2), 0.0)]],
)
def test_xirr_sin_solucion(flows: list[tuple[date, float]]) -> None:
    assert pf.xirr(flows) is None


def test_flujos_de_la_historia() -> None:
    ledger = pf.replay(
        [
            buy(1, JAN, "10", "100"),
            sell(2, date(2025, 1, 6), "10", "99"),
            cash(3, "withdrawal", date(2025, 1, 6), "400"),
        ],
        {},
        {},
    )
    flows = pf.history_flows(pf.build_history(ledger, PRICES, CALENDAR))

    assert flows == [
        (JAN, pytest.approx(-1000)),
        (date(2025, 1, 6), pytest.approx(400)),
        (date(2025, 1, 7), pytest.approx(590)),
    ]


# --- Mezcla fija de hoy --------------------------------------------------------------------


def test_mezcla_fija_con_efectivo_y_un_activo_que_empezo_despues() -> None:
    days = pd.bdate_range("2025-01-06", periods=4)
    prices = pd.DataFrame(
        {"A": [100.0, 110.0, 110.0, np.nan], "B": [np.nan, 50.0, 45.0, np.nan]}, index=days
    )

    returns = pf.constant_mix_returns(prices, {"A": 0.5, "B": 0.3})

    # Día 1: solo hay dato de A, que carga con el 80 % invertido. Día 2: 0.5 × 0 % − 0.3 × 10 %.
    assert returns.index.tolist() == [days[1], days[2]]
    assert returns.tolist() == pytest.approx([0.8 * 0.10, -0.03])


def test_indice_desde_rendimientos() -> None:
    returns = pd.Series([0.1, -0.5], index=pd.bdate_range("2025-01-07", periods=2))

    index = pf.index_of(returns)

    assert index.tolist() == pytest.approx([100.0, 110.0, 55.0])
    assert index.index[0] == pd.Timestamp("2025-01-06")
    assert pf.index_of(pd.Series(dtype="float64")).empty
