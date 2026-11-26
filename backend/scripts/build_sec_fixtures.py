"""Genera los fixtures de la muestra de validación (PLAN.md 5.3) para pruebas de regresión.

Toma de `raw_responses` el último `companyfacts` de cada ticker (y de sus CIKs anteriores),
lo recorta a los tags del mapa de conceptos desde `--since`, y guarda en
`tests/fixtures/sec/`:

- `<TICKER>-<CIK>.json.gz`: hechos recortados, con el formato de la SEC.
- `expected.json`: cierre fiscal, splits y las cifras normalizadas que la prueba compara.

No llama a la SEC: los tickers deben haberse abierto antes en la app. Uso, contra la base
donde están los datos:

    DATABASE_URL=... uv run python scripts/build_sec_fixtures.py [TICKER ...]
"""

import argparse
import gzip
import json
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CompanyProfile, CorporateAction, Instrument
from app.db.session import get_sessionmaker
from app.normalization.xbrl import (
    PERIODIC_FORMS,
    TAXONOMY,
    load_concepts,
    merge_company_facts,
    normalize,
)
from app.providers.schemas import CompanyFacts
from app.providers.sec_edgar import parse_company_facts
from app.services.fundamentals import load_predecessors, raw_company_facts

SAMPLE = ["AAPL", "MSFT", "NVDA", "WMT", "AMZN", "KO", "JPM", "XOM", "MCD", "RIVN", "CRWV"]
OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "sec"
FY_CONCEPTS = [
    "revenue",
    "net_income",
    "operating_cash_flow",
    "capex",
    "fcf",
    "total_assets",
    "total_liabilities",
    "equity",
    "eps_diluted",
    "diluted_shares",
]
TTM_CONCEPTS = ["revenue", "net_income", "eps_diluted", "diluted_shares", "total_debt"]
LAST_YEARS = 3


def trim(facts: CompanyFacts, since: date) -> dict[str, Any]:
    """Solo los tags y unidades del mapa, de 10-K/10-Q con cierre desde `since`."""
    wanted = {(tag, spec.unit) for spec in load_concepts().values() for tag in spec.all_tags}
    tags: dict[str, Any] = {}
    for tag, units in facts.facts.get(TAXONOMY, {}).items():
        for unit, values in units.items():
            if (tag, unit) not in wanted:
                continue
            kept = [
                v.model_dump(mode="json", exclude_none=True)
                for v in values
                if v.form in PERIODIC_FORMS and v.end >= since
            ]
            if kept:
                tags.setdefault(tag, {"units": {}})["units"][unit] = kept
    return {"cik": facts.cik, "entityName": facts.entity_name, "facts": {TAXONOMY: tags}}


def expected_values(
    facts: CompanyFacts, fye: str | None, splits: list[tuple[date, float]]
) -> dict[str, Any]:
    rows = normalize(facts, fye, splits=splits).rows
    fy: dict[str, dict[str, float]] = {}
    for r in rows:
        if r.period_type == "FY" and r.concept in FY_CONCEPTS:
            fy.setdefault(r.period_end.isoformat(), {})[r.concept] = r.value
    ttm_end = max((r.period_end for r in rows if r.period_type == "TTM"), default=None)
    ttm = {
        r.concept: r.value
        for r in rows
        if r.period_type == "TTM" and r.period_end == ttm_end and r.concept in TTM_CONCEPTS
    }
    last = sorted(fy)[-LAST_YEARS:]
    return {
        "fy": {end: fy[end] for end in last},
        "ttm_end": ttm_end.isoformat() if ttm_end else None,
        "ttm": ttm,
    }


def build(session: Session, symbol: str, since: date) -> dict[str, Any]:
    inst = session.scalars(select(Instrument).where(Instrument.symbol == symbol)).one()
    profile = session.get(CompanyProfile, inst.id)
    if inst.cik is None or profile is None:
        raise SystemExit(f"{symbol}: sin datos de la SEC; ábrelo primero en la app")
    ciks = (inst.cik, *load_predecessors().get(inst.cik, ()))
    raw = raw_company_facts(session, inst.id, set(ciks))
    missing = [c for c in ciks if c not in raw]
    if missing:
        raise SystemExit(f"{symbol}: faltan respuestas crudas de los CIK {missing}")

    trimmed = {}
    for cik in ciks:
        payload = trim(raw[cik], since)
        path = OUT / f"{symbol}-{cik}.json.gz"
        path.write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), 9))
        trimmed[cik] = parse_company_facts(payload)
        print(f"{path.name}: {path.stat().st_size / 1024:.0f} KB")

    splits = [
        (d, v)
        for d, v in session.execute(
            select(CorporateAction.date, CorporateAction.value).where(
                CorporateAction.instrument_id == inst.id, CorporateAction.type == "split"
            )
        )
    ]
    merged = merge_company_facts(trimmed[ciks[0]], [trimmed[c] for c in ciks[1:]])
    expected = expected_values(merged, profile.fiscal_year_end, splits)

    # El recorte no debe cambiar las cifras que se comparan.
    full = merge_company_facts(raw[ciks[0]], [raw[c] for c in ciks[1:]])
    reference = expected_values(full, profile.fiscal_year_end, splits)
    if reference != expected:
        raise SystemExit(f"{symbol}: el recorte desde {since} cambia las cifras esperadas")

    return {
        "ciks": list(ciks),
        "fiscal_year_end": profile.fiscal_year_end,
        "splits": [[d.isoformat(), v] for d, v in splits],
        **expected,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("tickers", nargs="*", default=SAMPLE)
    parser.add_argument("--since", type=date.fromisoformat, default=date(2019, 1, 1))
    args = parser.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    expected_path = OUT / "expected.json"
    expected = json.loads(expected_path.read_text()) if expected_path.exists() else {}
    with get_sessionmaker()() as session:
        for symbol in args.tickers:
            expected[symbol] = build(session, symbol, args.since)
    expected_path.write_text(json.dumps(dict(sorted(expected.items())), indent=1) + "\n")
    print(f"{expected_path.name}: {len(expected)} tickers")


if __name__ == "__main__":
    main()
