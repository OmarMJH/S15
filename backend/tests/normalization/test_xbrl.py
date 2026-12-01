from datetime import date

import pytest

from app.normalization.xbrl import (
    FinancialRow,
    FiscalYearEnd,
    NormalizationResult,
    infer_fiscal_year_end,
    load_concepts,
    merge_company_facts,
    normalize,
)
from tests.normalization.factsbuilder import Facts

D = date
Q_2023 = [D(2023, 3, 31), D(2023, 6, 30), D(2023, 9, 30), D(2023, 12, 31)]
Q_2024 = [D(2024, 3, 31), D(2024, 6, 30), D(2024, 9, 30), D(2024, 12, 31)]


def row(result: NormalizationResult, period_type: str, end: date, concept: str) -> FinancialRow:
    matches = [
        r
        for r in result.rows
        if r.period_type == period_type and r.period_end == end and r.concept == concept
    ]
    assert len(matches) == 1, f"{concept} {period_type} {end}: {matches}"
    return matches[0]


def values(result: NormalizationResult, period_type: str, concept: str) -> dict[date, float]:
    return {
        r.period_end: r.value
        for r in result.rows
        if r.period_type == period_type and r.concept == concept
    }


@pytest.fixture
def calendar_company() -> NormalizationResult:
    """Año calendario: resultados trimestrales directos; flujo de efectivo solo acumulado."""
    f = Facts()
    f.quarters("Revenues", D(2023, 1, 1), Q_2023[:3], [100, 110, 120])
    f.add("Revenues", D(2023, 12, 31), 460, start=D(2023, 1, 1), form="10-K")
    f.quarters("Revenues", D(2024, 1, 1), Q_2024[:3], [130, 140, 150])
    f.add("Revenues", D(2024, 12, 31), 600, start=D(2024, 1, 1), form="10-K", fy=2024, fp="FY")
    # Comparativo del año anterior dentro del 10-K de 2024: fy/fp son del filing, no del periodo.
    f.add(
        "Revenues",
        D(2023, 12, 31),
        460,
        start=D(2023, 1, 1),
        form="10-K",
        fy=2024,
        fp="FY",
        filed=D(2025, 2, 20),
    )

    f.ytd("NetCashProvidedByUsedInOperatingActivities", D(2023, 1, 1), Q_2023, [30, 70, 120, 180])
    f.ytd("NetCashProvidedByUsedInOperatingActivities", D(2024, 1, 1), Q_2024, [35, 80, 130, 200])
    f.ytd("PaymentsToAcquirePropertyPlantAndEquipment", D(2023, 1, 1), Q_2023, [5, 12, 20, 30])
    f.ytd("PaymentsToAcquirePropertyPlantAndEquipment", D(2024, 1, 1), Q_2024, [10, 20, 30, 45])

    f.quarters("NetIncomeLoss", D(2024, 1, 1), Q_2024[:3], [20, 21, 22])
    f.add("NetIncomeLoss", D(2024, 12, 31), 90, start=D(2024, 1, 1), form="10-K")

    f.quarters(
        "EarningsPerShareDiluted", D(2023, 1, 1), Q_2023[:3], [1.0, 1.1, 1.2], unit="USD/shares"
    )
    f.add(
        "EarningsPerShareDiluted",
        D(2023, 12, 31),
        4.6,
        start=D(2023, 1, 1),
        form="10-K",
        unit="USD/shares",
    )
    f.quarters(
        "EarningsPerShareDiluted", D(2024, 1, 1), Q_2024[:3], [1.3, 1.4, 1.5], unit="USD/shares"
    )
    f.add(
        "EarningsPerShareDiluted",
        D(2024, 12, 31),
        6.0,
        start=D(2024, 1, 1),
        form="10-K",
        unit="USD/shares",
    )

    f.quarters(
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        D(2024, 1, 1),
        Q_2024[:3],
        [100, 99, 98],
        unit="shares",
    )
    f.add(
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        D(2024, 12, 31),
        98.5,
        start=D(2024, 1, 1),
        form="10-K",
        unit="shares",
    )

    ends = Q_2023 + Q_2024
    assets = [1000.0 + 10 * i for i in range(8)]
    f.instants("Assets", ends, assets)
    f.instants("Liabilities", ends, [600.0] * 8)
    f.instants("StockholdersEquity", ends, [a - 600 for a in assets])
    return normalize(f.build(), "1231")


def test_trimestres_directos_y_q4_derivado(calendar_company: NormalizationResult) -> None:
    q = values(calendar_company, "Q", "revenue")
    assert [q[e] for e in Q_2023] == [100, 110, 120, 130]  # Q4 = 460 − 330
    assert [q[e] for e in Q_2024] == [130, 140, 150, 180]  # Q4 = 600 − 420
    q4 = row(calendar_company, "Q", D(2024, 12, 31), "revenue")
    assert q4.derived
    assert (q4.fiscal_year, q4.fiscal_quarter, q4.period_start) == (2024, 4, D(2024, 10, 1))
    assert not row(calendar_company, "Q", D(2024, 6, 30), "revenue").derived


def test_flujo_de_efectivo_acumulado_se_desacumula(calendar_company: NormalizationResult) -> None:
    q = values(calendar_company, "Q", "operating_cash_flow")
    assert [q[e] for e in Q_2023] == [30, 40, 50, 60]
    assert [q[e] for e in Q_2024] == [35, 45, 50, 70]
    assert not row(calendar_company, "Q", D(2024, 3, 31), "operating_cash_flow").derived
    assert row(calendar_company, "Q", D(2024, 9, 30), "operating_cash_flow").derived


def test_anuales_y_comparativos_por_fechas(calendar_company: NormalizationResult) -> None:
    fy2023 = row(calendar_company, "FY", D(2023, 12, 31), "revenue")
    assert (fy2023.value, fy2023.fiscal_year, fy2023.fiscal_quarter) == (460, 2023, None)
    assert fy2023.period_start == D(2023, 1, 1)
    assert row(calendar_company, "FY", D(2024, 12, 31), "revenue").value == 600


def test_ttm_suma_cuatro_trimestres(calendar_company: NormalizationResult) -> None:
    ttm = row(calendar_company, "TTM", D(2024, 9, 30), "revenue")
    assert ttm.value == 150 + 140 + 130 + 130
    assert ttm.period_start == D(2023, 10, 1)
    assert ttm.derived  # incluye el Q4 derivado de 2023
    assert (
        row(calendar_company, "TTM", D(2024, 9, 30), "operating_cash_flow").value
        == 50 + 45 + 35 + 60
    )
    # Sin cuatro trimestres previos no hay TTM.
    assert D(2023, 9, 30) not in values(calendar_company, "TTM", "revenue")


def test_eps_ttm_es_la_suma_de_los_eps_trimestrales(calendar_company: NormalizationResult) -> None:
    q = values(calendar_company, "Q", "eps_diluted")
    assert q[D(2023, 12, 31)] == pytest.approx(1.3)  # 4.6 − 3.3
    assert q[D(2024, 12, 31)] == pytest.approx(1.8)  # 6.0 − 4.2
    assert row(calendar_company, "TTM", D(2024, 6, 30), "eps_diluted").value == pytest.approx(
        1.4 + 1.3 + 1.3 + 1.2
    )


def test_acciones_promedio_no_se_suman(calendar_company: NormalizationResult) -> None:
    q = values(calendar_company, "Q", "diluted_shares")
    assert q[D(2024, 12, 31)] == pytest.approx(4 * 98.5 - (100 + 99 + 98))
    assert row(calendar_company, "FY", D(2024, 12, 31), "diluted_shares").value == 98.5
    assert (
        row(calendar_company, "TTM", D(2024, 9, 30), "diluted_shares").value == 98
    )  # último trimestre


def test_saldos_al_cierre_de_cada_periodo(calendar_company: NormalizationResult) -> None:
    assert row(calendar_company, "Q", D(2024, 6, 30), "total_assets").value == 1050
    assert row(calendar_company, "FY", D(2024, 12, 31), "total_assets").value == 1070
    assert row(calendar_company, "TTM", D(2024, 6, 30), "total_assets").value == 1050
    assert row(calendar_company, "FY", D(2024, 12, 31), "total_assets").period_start is None


def test_conceptos_derivados(calendar_company: NormalizationResult) -> None:
    fcf = row(calendar_company, "FY", D(2024, 12, 31), "fcf")
    assert fcf.value == 200 - 45
    assert fcf.derived
    assert fcf.source_tag == "operating_cash_flow-capex"
    assert row(calendar_company, "TTM", D(2024, 12, 31), "fcf").value == 200 - 45


def test_sin_issues_con_datos_completos(calendar_company: NormalizationResult) -> None:
    assert calendar_company.issues == []
    assert calendar_company.fiscal_year_end == FiscalYearEnd(12, 31)


def test_apple_cierre_de_52_53_semanas() -> None:
    # FY2023 cerró el 30-sep-2023 (53 semanas); FY2024 el 28-sep-2024.
    ends_fy24 = [D(2023, 12, 30), D(2024, 3, 30), D(2024, 6, 29), D(2024, 9, 28)]
    f = Facts()
    f.add(
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        D(2023, 9, 30),
        383_285,
        start=D(2022, 9, 25),
        form="10-K",
    )
    f.quarters(
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        D(2023, 10, 1),
        ends_fy24[:3],
        [119_575, 90_753, 85_777],
    )
    f.add(
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        D(2024, 9, 28),
        391_035,
        start=D(2023, 10, 1),
        form="10-K",
    )

    result = normalize(f.build(), "0928")

    q1 = row(result, "Q", D(2023, 12, 30), "revenue")
    assert (q1.fiscal_year, q1.fiscal_quarter) == (2024, 1)
    q4 = row(result, "Q", D(2024, 9, 28), "revenue")
    assert (q4.fiscal_year, q4.fiscal_quarter, q4.value) == (
        2024,
        4,
        391_035 - 119_575 - 90_753 - 85_777,
    )
    assert row(result, "FY", D(2023, 9, 30), "revenue").fiscal_year == 2023


def test_nvidia_anio_fiscal_que_cierra_en_enero() -> None:
    f = Facts()
    f.add("Revenues", D(2024, 10, 27), 35_082, start=D(2024, 7, 29))
    f.add("Revenues", D(2025, 1, 26), 130_497, start=D(2024, 1, 29), form="10-K")

    result = normalize(f.build(), "0126")

    q3 = row(result, "Q", D(2024, 10, 27), "revenue")
    assert (q3.fiscal_year, q3.fiscal_quarter) == (2025, 3)
    assert row(result, "FY", D(2025, 1, 26), "revenue").fiscal_year == 2025


def test_enmienda_reemplaza_el_valor() -> None:
    f = Facts()
    f.quarters("Revenues", D(2023, 1, 1), Q_2023[:3], [100, 110, 120])
    f.add("Revenues", D(2023, 12, 31), 460, start=D(2023, 1, 1), form="10-K", filed=D(2024, 2, 15))
    f.add("Revenues", D(2023, 12, 31), 470, start=D(2023, 1, 1), form="10-K/A", filed=D(2024, 5, 1))

    result = normalize(f.build(), "1231")

    fy = row(result, "FY", D(2023, 12, 31), "revenue")
    assert (fy.value, fy.filed) == (470, D(2024, 5, 1))
    assert row(result, "Q", D(2023, 12, 31), "revenue").value == 470 - 330


def test_cambio_de_tag_con_asc_606_mantiene_la_serie() -> None:
    f = Facts()
    f.add("SalesRevenueNet", D(2017, 12, 31), 900, start=D(2017, 1, 1), form="10-K")
    f.add(
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        D(2018, 12, 31),
        1000,
        start=D(2018, 1, 1),
        form="10-K",
    )
    # El 10-K de 2018 reporta 2017 con ambos tags: gana el de mayor prioridad.
    f.add(
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        D(2017, 12, 31),
        905,
        start=D(2017, 1, 1),
        form="10-K",
        filed=D(2019, 2, 1),
    )

    result = normalize(f.build(), "1231")

    fy2017 = row(result, "FY", D(2017, 12, 31), "revenue")
    assert (fy2017.value, fy2017.source_tag) == (
        905,
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    )
    assert row(result, "FY", D(2018, 12, 31), "revenue").value == 1000


def test_tag_antiguo_cubre_los_anios_sin_tag_nuevo() -> None:
    f = Facts()
    f.add("SalesRevenueNet", D(2016, 12, 31), 800, start=D(2016, 1, 1), form="10-K")
    f.add(
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        D(2018, 12, 31),
        1000,
        start=D(2018, 1, 1),
        form="10-K",
    )

    result = normalize(f.build(), "1231")

    assert row(result, "FY", D(2016, 12, 31), "revenue").source_tag == "SalesRevenueNet"


def test_deuda_de_corto_plazo_por_componentes_y_deuda_total() -> None:
    end = D(2024, 12, 31)
    f = Facts()
    f.add("LongTermDebtNoncurrent", end, 300, form="10-K")
    f.add("LongTermDebtCurrent", end, 50, form="10-K")
    f.add("CommercialPaper", end, 20, form="10-K")
    f.add("CashAndCashEquivalentsAtCarryingValue", end, 40, form="10-K")
    f.add("ShortTermInvestments", end, 10, form="10-K")

    result = normalize(f.build(), "1231")

    std = row(result, "FY", end, "short_term_debt")
    assert (std.value, std.source_tag) == (70, "LongTermDebtCurrent+CommercialPaper")
    assert row(result, "FY", end, "total_debt").value == 370
    assert row(result, "FY", end, "cash_and_sti").value == 50


def test_utilidad_bruta_derivada_solo_si_no_se_reporta() -> None:
    end, start = D(2024, 12, 31), D(2024, 1, 1)
    base = Facts()
    base.add("Revenues", end, 1000, start=start, form="10-K")
    base.add("CostOfRevenue", end, 600, start=start, form="10-K")
    derived = normalize(base.build(), "1231")
    assert row(derived, "FY", end, "gross_profit").value == 400

    base.add("GrossProfit", end, 420, start=start, form="10-K")
    reported = normalize(base.build(), "1231")
    gp = row(reported, "FY", end, "gross_profit")
    assert (gp.value, gp.derived) == (420, False)


def test_formas_no_periodicas_se_ignoran() -> None:
    f = Facts()
    f.add("Revenues", D(2024, 12, 31), 1000, start=D(2024, 1, 1), form="10-K")
    f.add("Revenues", D(2024, 12, 31), 9999, start=D(2024, 1, 1), form="8-K", filed=D(2025, 6, 1))

    result = normalize(f.build(), "1231")

    assert row(result, "FY", D(2024, 12, 31), "revenue").value == 1000
    assert all(s.fact.form != "8-K" for s in result.facts)


def test_issues_de_calidad() -> None:
    end = D(2024, 12, 31)
    f = Facts()
    f.add("Revenues", end, -5, start=D(2024, 1, 1), form="10-K")
    f.quarters(
        "Revenues", D(2022, 1, 1), [D(2022, 3, 31), D(2022, 6, 30), D(2022, 9, 30)], [9, 9, 9]
    )
    f.add("Revenues", D(2022, 12, 31), 36, start=D(2022, 1, 1), form="10-K")
    f.add("Revenues", D(2023, 3, 31), 10, start=D(2023, 1, 1))  # 2023 sin Q2–Q4
    f.add("Revenues", D(2024, 3, 31), 10, start=D(2024, 1, 1))
    f.add("Assets", end, 1000, form="10-K")
    f.add("Liabilities", end, 500, form="10-K")
    f.add("StockholdersEquity", end, 400, form="10-K")  # 500 + 400 ≠ 1000

    checks = {i.check: i.details for i in normalize(f.build(), "1231").issues}

    assert checks["balance_no_cuadra"]["periods"] == ["2024-12-31"]
    assert checks["signo_inesperado"]["concept"] == "revenue"
    assert checks["periodo_faltante"]["periods"] == ["FY2023Q2", "FY2023Q3", "FY2023Q4"]
    concept_issues = [
        i for i in normalize(f.build(), "1231").issues if i.check == "concepto_sin_datos"
    ]
    assert {i.details["concept"] for i in concept_issues} == {"net_income", "operating_cash_flow"}


def test_sin_hechos_us_gaap() -> None:
    # Emisor que reporta 20-F con IFRS: no hay tags us-gaap (PLAN.md 3.9).
    f = Facts()
    f.add("Revenue", D(2024, 12, 31), 1000, start=D(2024, 1, 1), form="20-F", taxonomy="ifrs-full")

    result = normalize(f.build(), None)

    assert result.rows == []
    assert [i.check for i in result.issues] == ["sin_datos_xbrl"]


def test_inferir_cierre_fiscal_del_10k_mas_reciente() -> None:
    f = Facts()
    f.add("Revenues", D(2024, 6, 30), 1000, start=D(2023, 7, 1), form="10-K")
    assert infer_fiscal_year_end(f.build()) == FiscalYearEnd(6, 30)
    assert normalize(f.build(), None).fiscal_year_end == FiscalYearEnd(6, 30)


@pytest.mark.parametrize(
    ("mmdd", "end", "expected"),
    [
        ("1231", D(2024, 3, 31), (2024, 1)),
        ("1231", D(2024, 12, 31), (2024, 4)),
        ("0630", D(2024, 6, 30), (2024, 4)),  # Microsoft
        ("0630", D(2024, 9, 30), (2025, 1)),
        ("0131", D(2024, 1, 31), (2024, 4)),  # Walmart
        ("0928", D(2023, 9, 30), (2023, 4)),  # Apple, 53 semanas
        ("0928", D(2022, 9, 24), (2022, 4)),
        ("0126", D(2024, 1, 28), (2024, 4)),  # NVIDIA
    ],
)
def test_periodo_fiscal(mmdd: str, end: date, expected: tuple[int, int]) -> None:
    assert FiscalYearEnd.parse(mmdd).period(end) == expected


def test_cierre_fiscal_invalido() -> None:
    with pytest.raises(ValueError, match="MMDD"):
        FiscalYearEnd.parse("septiembre")


def test_mapa_de_conceptos_valido() -> None:
    concepts = load_concepts()
    assert concepts["revenue"].tags[:2] == (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    )
    assert concepts["eps_diluted"].unit == "USD/shares"
    assert concepts["diluted_shares"].unit == "shares"
    assert concepts["short_term_debt"].sum_of == (
        "LongTermDebtCurrent",
        "ShortTermBorrowings",
        "CommercialPaper",
    )


def test_ajuste_por_splits_posteriores_al_filing() -> None:
    # NVIDIA: EPS de FY2023 presentado antes del split 10:1 (jun-2024); FY2025 ya ajustado.
    f = Facts()
    start23, end23 = D(2022, 1, 31), D(2023, 1, 29)
    start25, end25 = D(2024, 1, 29), D(2025, 1, 26)
    f.add(
        "EarningsPerShareDiluted",
        end23,
        1.74,
        start=start23,
        form="10-K",
        unit="USD/shares",
        filed=D(2023, 2, 24),
    )
    f.add(
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        end23,
        2_507,
        start=start23,
        form="10-K",
        unit="shares",
        filed=D(2023, 2, 24),
    )
    f.add(
        "EarningsPerShareDiluted",
        end25,
        2.94,
        start=start25,
        form="10-K",
        unit="USD/shares",
        filed=D(2025, 2, 26),
    )
    f.add("Revenues", end23, 26_974, start=start23, form="10-K", filed=D(2023, 2, 24))
    splits = [(D(2024, 6, 10), 10.0)]

    result = normalize(f.build(), "0126", splits=splits)

    assert row(result, "FY", end23, "eps_diluted").value == pytest.approx(0.174)
    assert row(result, "FY", end23, "diluted_shares").value == pytest.approx(25_070)
    assert row(result, "FY", end25, "eps_diluted").value == pytest.approx(2.94)  # ya ajustado
    assert row(result, "FY", end23, "revenue").value == 26_974  # montos en USD no cambian
    # Los hechos guardados quedan como los reportó la empresa.
    eps_facts = [s.fact.val for s in result.facts if s.tag == "EarningsPerShareDiluted"]
    assert 1.74 in eps_facts


def test_factor_de_split_inverso() -> None:
    from app.normalization.xbrl import split_factor

    splits = [(D(2020, 1, 1), 4.0), (D(2023, 6, 1), 0.1)]
    assert split_factor(D(2019, 6, 1), splits) == pytest.approx(0.4)
    assert split_factor(D(2021, 6, 1), splits) == pytest.approx(0.1)
    assert split_factor(D(2024, 1, 1), splits) == 1.0


def test_ingresos_totales_ganan_a_las_ventas_netas() -> None:
    # Walmart FY2025: total de ingresos (con membresías) y ventas netas (ASC 606).
    f = Facts()
    start, end = D(2024, 2, 1), D(2025, 1, 31)
    f.add("Revenues", end, 680_985, start=start, form="10-K")
    f.add(
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        end,
        674_538,
        start=start,
        form="10-K",
    )

    revenue = row(normalize(f.build(), "0131"), "FY", end, "revenue")

    assert (revenue.value, revenue.source_tag) == (680_985, "Revenues")


def mcd_like(shares_scale: float) -> Facts:
    """Utilidad, EPS y acciones de 2024; las acciones en la escala indicada."""
    f = Facts()
    start, end = D(2024, 1, 1), D(2024, 12, 31)
    f.add("NetIncomeLoss", end, 8_223_000_000, start=start, form="10-K")
    f.add("EarningsPerShareDiluted", end, 11.39, start=start, form="10-K", unit="USD/shares")
    f.add("EarningsPerShareBasic", end, 11.45, start=start, form="10-K", unit="USD/shares")
    for tag, shares in (
        ("WeightedAverageNumberOfDilutedSharesOutstanding", 721_900_000),
        ("WeightedAverageNumberOfSharesOutstandingBasic", 718_300_000),
    ):
        f.add(tag, end, shares * shares_scale, start=start, form="10-K", unit="shares")
    return f


def test_acciones_reportadas_en_millones_se_corrigen() -> None:
    # McDonald's reporta 721.9 con unidad `shares` desde su 10-K de 2023.
    result = normalize(mcd_like(1e-6).build(), "1231")

    diluted = row(result, "FY", D(2024, 12, 31), "diluted_shares")
    assert diluted.value == pytest.approx(721_900_000)
    assert diluted.source_tag == "WeightedAverageNumberOfDilutedSharesOutstanding ×1,000,000"
    assert row(result, "FY", D(2024, 12, 31), "basic_shares").value == pytest.approx(718_300_000)
    issue = next(i for i in result.issues if i.check == "escala_acciones_corregida")
    assert issue.details["periods"] == [
        "basic_shares 2024-12-31 (12 m)",
        "diluted_shares 2024-12-31 (12 m)",
    ]


def test_acciones_en_miles_tambien_se_corrigen() -> None:
    result = normalize(mcd_like(1e-3).build(), "1231")
    assert row(result, "FY", D(2024, 12, 31), "diluted_shares").value == pytest.approx(721_900_000)


def test_acciones_correctas_no_se_tocan() -> None:
    result = normalize(mcd_like(1).build(), "1231")

    assert row(result, "FY", D(2024, 12, 31), "diluted_shares").value == 721_900_000
    assert not [i for i in result.issues if i.check == "escala_acciones_corregida"]


def test_hechos_de_un_cik_anterior_completan_el_historial() -> None:
    # Reorganización como holding: el CIK nuevo solo trae 10-Q de 2026 (con comparativos
    # de 2025); el anterior, los 10-K hasta 2025.
    old = Facts()
    for year, value in ((2024, 339_000), (2025, 330_000)):
        old.add(
            "Revenues",
            D(year, 12, 31),
            value,
            start=D(year, 1, 1),
            form="10-K",
            filed=D(year + 1, 2, 20),
        )
    old.add("Revenues", D(2025, 9, 30), 85_000, start=D(2025, 7, 1), filed=D(2025, 11, 1))
    new = Facts()
    # El 10-Q del sucesor reexpresa el trimestre comparativo: gana por ser más reciente.
    new.add("Revenues", D(2025, 9, 30), 85_294, start=D(2025, 7, 1), filed=D(2026, 11, 2))
    new.add("Revenues", D(2026, 9, 30), 113_164, start=D(2026, 7, 1), filed=D(2026, 11, 2))

    merged = merge_company_facts(new.build(cik=2115436), [old.build(cik=34088)])
    result = normalize(merged, "1231")

    assert merged.cik == 2115436
    assert values(result, "FY", "revenue") == {D(2024, 12, 31): 339_000, D(2025, 12, 31): 330_000}
    assert row(result, "Q", D(2025, 9, 30), "revenue").value == 85_294
    assert row(result, "Q", D(2026, 9, 30), "revenue").value == 113_164


def test_combinar_sin_cik_anterior_no_cambia_nada() -> None:
    facts = mcd_like(1).build()
    assert merge_company_facts(facts, []) == facts


def test_primer_anio_incompleto_no_se_reporta_como_faltante() -> None:
    # El primer año con XBRL suele empezar a medio año (2009-2011).
    f = Facts()
    f.add("Revenues", D(2009, 9, 30), 10, start=D(2009, 7, 1))
    f.quarters(
        "Revenues", D(2010, 1, 1), [D(2010, 3, 31), D(2010, 6, 30), D(2010, 9, 30)], [1, 2, 3]
    )
    f.add("Revenues", D(2010, 12, 31), 10, start=D(2010, 1, 1), form="10-K")
    f.add("Revenues", D(2011, 3, 31), 4, start=D(2011, 1, 1))

    checks = {i.check for i in normalize(f.build(), "1231").issues}

    assert "periodo_faltante" not in checks


def test_balance_de_un_solo_filing_aunque_luego_se_reexprese_el_capital() -> None:
    # MSFT 2016: el 10-K de 2017 trae el balance; el de 2018 reexpresa solo el capital
    # (ASC 606) en el estado de cambios en el capital.
    end = D(2016, 6, 30)
    f = Facts()
    original = D(2017, 8, 2)
    f.add("Assets", end, 193_468, form="10-K", filed=original)
    f.add("Liabilities", end, 121_471, form="10-K", filed=original)
    f.add("StockholdersEquity", end, 71_997, form="10-K", filed=original)
    f.add("StockholdersEquity", end, 83_090, form="10-K", filed=D(2018, 8, 3))

    result = normalize(f.build(), "0630")

    assert row(result, "FY", end, "equity").value == 71_997
    assert not [i for i in result.issues if i.check == "balance_no_cuadra"]


def test_balance_reexpresado_completo_usa_el_filing_nuevo() -> None:
    end = D(2023, 12, 31)
    f = Facts()
    for filed, assets, equity in ((D(2024, 2, 1), 1000, 400), (D(2025, 2, 1), 1100, 500)):
        f.add("Assets", end, assets, form="10-K", filed=filed)
        f.add("Liabilities", end, 600, form="10-K", filed=filed)
        f.add("StockholdersEquity", end, equity, form="10-K", filed=filed)

    result = normalize(f.build(), "1231")

    assert (
        row(result, "FY", end, "total_assets").value,
        row(result, "FY", end, "equity").value,
    ) == (1100, 500)


def test_hecho_suelto_con_otra_fecha_no_hace_ambiguo_el_cierre() -> None:
    f = Facts()
    f.quarters("Revenues", D(2024, 1, 1), Q_2024[:3], [10, 11, 12])
    f.quarters("NetIncomeLoss", D(2024, 1, 1), Q_2024[:3], [1, 1, 1])
    # Dividendo declarado el 19-feb: cae en Q1, pero no es un cierre de trimestre.
    f.add(
        "CommonStockDividendsPerShareDeclared",
        D(2024, 2, 19),
        0.5,
        start=D(2024, 1, 1),
        unit="USD/shares",
    )

    checks = {i.check for i in normalize(f.build(), "1231").issues}

    assert "fin_de_periodo_ambiguo" not in checks


def test_dos_cierres_con_peso_en_el_mismo_trimestre_es_ambiguo() -> None:
    f = Facts()
    f.add("Revenues", D(2024, 3, 31), 10, start=D(2024, 1, 1))
    f.add("NetIncomeLoss", D(2024, 3, 31), 1, start=D(2024, 1, 1))
    f.add("Revenues", D(2024, 2, 29), 9, start=D(2023, 12, 1))
    f.add("NetIncomeLoss", D(2024, 2, 29), 1, start=D(2023, 12, 1))

    issues = {i.check: i.details for i in normalize(f.build(), "1231").issues}

    assert issues["fin_de_periodo_ambiguo"]["periods"] == ["FY2024Q1"]


def test_capital_temporal_cuenta_en_el_balance_y_el_pasivo_derivado() -> None:
    # NVDA ene-2016: obligación de conversión de convertibles entre pasivo y capital.
    end = D(2016, 1, 31)
    f = Facts()
    f.add("Assets", end, 7_370, form="10-K")
    f.add("LiabilitiesAndStockholdersEquity", end, 7_370, form="10-K")
    f.add("StockholdersEquity", end, 4_469, form="10-K")
    f.add("TemporaryEquityValueExcludingAdditionalPaidInCapital", end, 87, form="10-K")

    result = normalize(f.build(), "0131")

    liabilities = row(result, "FY", end, "total_liabilities")
    assert (liabilities.value, liabilities.source_tag) == (
        2_814,
        "liabilities_and_equity-equity-temporary_equity",
    )
    f.add("Liabilities", end, 2_814, form="10-K", filed=D(2016, 3, 17))
    assert not [i for i in normalize(f.build(), "0131").issues if i.check == "balance_no_cuadra"]


def test_deuda_total_reportada_si_no_hay_desglose() -> None:
    # CoreWeave 2026: el desglose corriente/no corriente va con tags propios de la empresa.
    end = D(2026, 9, 30)
    f = Facts()
    f.add("DebtInstrumentCarryingAmount", end, 47_505)
    f.add("Assets", end, 91_481)

    debt = row(normalize(f.build(), "1231"), "Q", end, "total_debt")

    assert (debt.value, debt.source_tag, debt.derived) == (
        47_505,
        "DebtInstrumentCarryingAmount",
        True,
    )


def test_con_desglose_no_se_usa_el_total_reportado() -> None:
    end = D(2025, 12, 31)
    f = Facts()
    f.add("LongTermDebtNoncurrent", end, 14_665, form="10-K")
    f.add("LongTermDebtCurrent", end, 6_708, form="10-K")
    f.add("DebtInstrumentCarryingAmount", end, 21_615, form="10-K")

    debt = row(normalize(f.build(), "1231"), "FY", end, "total_debt")

    assert (debt.value, debt.source_tag) == (21_373, "long_term_debt+short_term_debt")


def test_totales_del_balance_no_se_toman_de_otro_filing() -> None:
    # CoreWeave: su 10-K fecha al 31-mar-2025 un capital temporal que el balance del 10-Q
    # de esa fecha no trae (se convirtió en la OPI). El efectivo sí puede venir de otro filing.
    end = D(2025, 3, 31)
    f = Facts()
    q1 = D(2025, 5, 15)
    f.add("Assets", end, 21_860, filed=q1)
    f.add("Liabilities", end, 18_791, filed=q1)
    f.add("StockholdersEquity", end, 3_069, filed=q1)
    later = D(2026, 3, 2)
    f.add("TemporaryEquityCarryingAmountAttributableToParent", end, 1_722, form="10-K", filed=later)
    f.add("CashAndCashEquivalentsAtCarryingValue", end, 1_300, form="10-K", filed=later)

    result = normalize(f.build(), "1231")

    assert D(2025, 3, 31) not in values(result, "Q", "temporary_equity")
    assert row(result, "Q", end, "cash").value == 1_300
    assert not [i for i in result.issues if i.check == "balance_no_cuadra"]


def test_ancla_es_el_estado_de_situacion_no_una_tabla_de_datos_seleccionados() -> None:
    # JPM: el 10-K trae el activo total de cada trimestre en sus datos seleccionados, sin
    # el resto del balance. El balance de esa fecha sigue saliendo del 10-Q.
    end = D(2025, 9, 30)
    f = Facts()
    q3 = D(2025, 11, 4)
    f.add("Assets", end, 4_560_000, filed=q3)
    f.add("LiabilitiesAndStockholdersEquity", end, 4_560_000, filed=q3)
    f.add("Liabilities", end, 4_200_000, filed=q3)
    f.add("StockholdersEquity", end, 360_000, filed=q3)
    f.add("Assets", end, 4_560_000, form="10-K", filed=D(2026, 2, 13))

    result = normalize(f.build(), "1231")

    assert row(result, "Q", end, "total_liabilities").value == 4_200_000
    assert row(result, "Q", end, "total_assets").value == 4_560_000


def test_acciones_diluidas_iguales_a_las_basicas_si_el_eps_coincide() -> None:
    # XOM no reporta acciones diluidas desde 2014: EPS básico = diluido.
    start, end = D(2025, 1, 1), D(2025, 12, 31)
    f = Facts()
    f.add(
        "WeightedAverageNumberOfSharesOutstandingBasic",
        end,
        4_236e6,
        start=start,
        form="10-K",
        unit="shares",
    )
    f.add("EarningsPerShareBasic", end, 6.81, start=start, form="10-K", unit="USD/shares")
    f.add("EarningsPerShareDiluted", end, 6.81, start=start, form="10-K", unit="USD/shares")

    diluted = row(normalize(f.build(), "1231"), "FY", end, "diluted_shares")

    assert (diluted.value, diluted.source_tag, diluted.derived) == (4_236e6, "basic_shares", True)


def test_sin_eps_igual_no_se_inventan_acciones_diluidas() -> None:
    start, end = D(2025, 1, 1), D(2025, 12, 31)
    f = Facts()
    f.add(
        "WeightedAverageNumberOfSharesOutstandingBasic",
        end,
        1_000e6,
        start=start,
        form="10-K",
        unit="shares",
    )
    f.add("EarningsPerShareBasic", end, 2.00, start=start, form="10-K", unit="USD/shares")
    f.add("EarningsPerShareDiluted", end, 1.90, start=start, form="10-K", unit="USD/shares")

    assert D(2025, 12, 31) not in values(normalize(f.build(), "1231"), "FY", "diluted_shares")


def test_ebitda_sin_utilidad_de_operacion() -> None:
    start, end = D(2025, 1, 1), D(2025, 12, 31)
    f = Facts()
    pretax_tag = (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
        "ExtraordinaryItemsNoncontrollingInterest"
    )
    f.add(pretax_tag, end, 45_000, start=start, form="10-K")
    f.add("InterestExpense", end, 1_000, start=start, form="10-K")
    f.add("DepreciationDepletionAndAmortization", end, 24_000, start=start, form="10-K")

    ebitda = row(normalize(f.build(), "1231"), "FY", end, "ebitda")

    assert (ebitda.value, ebitda.source_tag) == (
        70_000,
        "pretax_income+interest_expense+depreciation_amortization",
    )


def test_activo_fijo_combinado_con_arrendamientos_como_respaldo() -> None:
    # AMZN: desde 2020 sus 10-Q solo traen el activo fijo junto con el arrendamiento financiero.
    combined = (
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAsset"
        "AfterAccumulatedDepreciationAndAmortization"
    )
    f = Facts()
    f.add("Revenues", D(2024, 12, 31), 600, start=D(2024, 1, 1), form="10-K")
    f.add("PropertyPlantAndEquipmentNet", D(2024, 12, 31), 250, form="10-K")
    f.add(combined, D(2024, 12, 31), 250, form="10-K")
    f.add("Revenues", D(2025, 3, 31), 160, start=D(2025, 1, 1))
    f.add(combined, D(2025, 3, 31), 280)

    result = normalize(f.build(), "1231")

    assert values(result, "FY", "ppe_net") == {D(2024, 12, 31): 250}
    assert row(result, "Q", D(2025, 3, 31), "ppe_net").value == 280
    assert row(result, "Q", D(2025, 3, 31), "ppe_net").source_tag == combined


def test_empresa_sin_deuda_reportada_tiene_deuda_cero() -> None:
    f = Facts()
    f.add("Revenues", D(2024, 12, 31), 600, start=D(2024, 1, 1), form="10-K")
    f.add("Assets", D(2024, 12, 31), 1000, form="10-K")
    f.add("Assets", D(2025, 3, 31), 1100)

    result = normalize(f.build(), "1231")

    assert values(result, "FY", "total_debt") == {D(2024, 12, 31): 0.0}
    assert row(result, "FY", D(2024, 12, 31), "total_debt").source_tag == "sin_deuda_reportada"
    assert row(result, "Q", D(2025, 3, 31), "total_debt").value == 0.0


def test_con_deuda_en_algun_periodo_no_se_supone_cero() -> None:
    f = Facts()
    f.add("Assets", D(2023, 12, 31), 900, form="10-K")
    f.add("LongTermDebt", D(2023, 12, 31), 50, form="10-K")
    f.add("Assets", D(2024, 12, 31), 1000, form="10-K")

    result = normalize(f.build(), "1231")

    assert values(result, "FY", "total_debt") == {D(2023, 12, 31): 50}
