"""Regresión con datos reales de la muestra de validación (PLAN.md 5.3, spike 0.6).

Los fixtures son `companyfacts` de la SEC recortados a los tags del mapa desde 2019
(`scripts/build_sec_fixtures.py`). `expected.json` guarda las cifras normalizadas; las
anclas de abajo son cifras de los 10-K, comprobadas a mano.
"""

import gzip
import json
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from app.normalization.xbrl import NormalizationResult, merge_company_facts, normalize
from app.providers.sec_edgar import parse_company_facts

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sec"
EXPECTED: dict[str, Any] = json.loads((FIXTURES / "expected.json").read_text())
M = 1_000_000


@cache
def normalized(ticker: str) -> NormalizationResult:
    spec = EXPECTED[ticker]
    facts = [
        parse_company_facts(
            json.loads(gzip.decompress((FIXTURES / f"{ticker}-{cik}.json.gz").read_bytes()))
        )
        for cik in spec["ciks"]
    ]
    splits = [(date.fromisoformat(d), v) for d, v in spec["splits"]]
    return normalize(
        merge_company_facts(facts[0], facts[1:]), spec["fiscal_year_end"], splits=splits
    )


def value(ticker: str, period_type: str, end: str, concept: str) -> float | None:
    for r in normalized(ticker).rows:
        if (
            r.period_type == period_type
            and r.period_end.isoformat() == end
            and r.concept == concept
        ):
            return r.value
    return None


@pytest.mark.parametrize("ticker", sorted(EXPECTED))
def test_cifras_normalizadas_no_cambian(ticker: str) -> None:
    spec = EXPECTED[ticker]
    for end, concepts in spec["fy"].items():
        for concept, expected in concepts.items():
            assert value(ticker, "FY", end, concept) == pytest.approx(expected, rel=1e-9), (
                f"{ticker} FY {end} {concept}"
            )
    for concept, expected in spec["ttm"].items():
        assert value(ticker, "TTM", spec["ttm_end"], concept) == pytest.approx(
            expected, rel=1e-9
        ), f"{ticker} TTM {concept}"


@pytest.mark.parametrize(
    ("ticker", "end", "concept", "expected"),
    [
        # Cifras del 10-K (millones de USD; EPS en USD, ajustado por splits posteriores).
        ("AAPL", "2024-09-28", "revenue", 391_035 * M),
        ("AAPL", "2024-09-28", "net_income", 93_736 * M),
        ("AAPL", "2024-09-28", "total_assets", 364_980 * M),
        ("MSFT", "2024-06-30", "revenue", 245_122 * M),
        ("MSFT", "2024-06-30", "net_income", 88_136 * M),
        ("NVDA", "2025-01-26", "revenue", 130_497 * M),
        ("NVDA", "2025-01-26", "net_income", 72_880 * M),
        ("WMT", "2025-01-31", "revenue", 680_985 * M),  # total con membresías, no ventas netas
        ("WMT", "2025-01-31", "net_income", 19_436 * M),
        ("AMZN", "2024-12-31", "revenue", 637_959 * M),
        ("AMZN", "2024-12-31", "net_income", 59_248 * M),
        ("KO", "2024-12-31", "revenue", 47_061 * M),
        ("KO", "2024-12-31", "net_income", 10_631 * M),
        ("JPM", "2024-12-31", "revenue", 177_556 * M),
        ("JPM", "2024-12-31", "net_income", 58_471 * M),
        ("XOM", "2024-12-31", "revenue", 349_585 * M),  # historial del CIK anterior
        ("XOM", "2024-12-31", "net_income", 33_680 * M),
        ("MCD", "2024-12-31", "revenue", 25_920 * M),
        ("MCD", "2024-12-31", "net_income", 8_223 * M),
        ("MCD", "2024-12-31", "diluted_shares", 721.9 * M),  # reportado como 721.9 "shares"
        ("CRWV", "2024-12-31", "revenue", 1_915 * M),
        ("CRWV", "2024-12-31", "net_income", -863 * M),
    ],
)
def test_anclas_del_10k(ticker: str, end: str, concept: str, expected: float) -> None:
    assert value(ticker, "FY", end, concept) == pytest.approx(expected, rel=5e-4)


@pytest.mark.parametrize(
    ("ticker", "end", "reported", "split"),
    [
        ("NVDA", "2024-01-28", 11.93, 10),  # split 10:1 de jun-2024
        ("WMT", "2023-01-31", 4.27, 3),  # split 3:1 de feb-2024
        ("AMZN", "2021-12-31", 64.81, 20),  # split 20:1 de jun-2022
    ],
)
def test_eps_historico_ajustado_por_split(
    ticker: str, end: str, reported: float, split: int
) -> None:
    assert value(ticker, "FY", end, "eps_diluted") == pytest.approx(reported / split, abs=0.01)


def test_sin_avisos_inesperados() -> None:
    allowed = {
        "KO": {"escala_acciones_corregida"},  # 10-Q de 2018: comparativos de 2017 en millones
        "MCD": {"escala_acciones_corregida"},  # desde el 10-K de 2023
        "CRWV": {"balance_no_cuadra"},  # 2025: partida con tag propio de la empresa
    }
    for ticker in EXPECTED:
        checks = {i.check for i in normalized(ticker).issues}
        assert checks <= allowed.get(ticker, set()), ticker
