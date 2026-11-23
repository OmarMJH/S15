"""Carga y normalización de fundamentales desde la SEC (PLAN.md 3.3, 3.5 y 3.7).

1. `submissions`: perfil (SIC, cierre fiscal, tipo de filer) y último 10-K/10-Q.
2. Emisores 20-F/40-F: fundamentales no disponibles (PLAN.md 3.9); se detiene aquí.
3. `companyfacts` solo si hay un filing más reciente que el último procesado (o `force`).
4. Normaliza → `xbrl_facts`, `financials` y `fundamental_metrics` (FY y TTM).
"""

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.analytics.ratios import cagr_metrics, fundamental_metrics
from app.db.models import (
    CompanyProfile,
    CorporateAction,
    Financial,
    FundamentalMetric,
    Instrument,
    XbrlFact,
)
from app.db.upsert import upsert
from app.normalization.xbrl import FinancialRow, normalize
from app.providers.base import AllProvidersFailed, ProviderChain
from app.providers.registry import FundamentalsProvider
from app.services import freshness
from app.services.quality import Issue

log = logging.getLogger(__name__)

DATASET = "fundamentals"
FOREIGN_FILERS = frozenset({"20-F", "40-F"})
CAGR_CONCEPTS = ("revenue", "eps_diluted", "fcf", "dividends_per_share")

Status = Literal["updated", "unchanged", "foreign", "no_cik"]


@dataclass
class FundamentalsRefresh:
    instrument_id: int
    status: Status
    filer_type: str | None = None
    rows: int = 0
    metrics: int = 0
    issues: list[Issue] = field(default_factory=list)


def is_financial_company(sic: str | None) -> bool:
    """Bancos, aseguradoras y bienes raíces/REITs (SIC 6000–6799): ratios que no aplican → N/A."""
    return sic is not None and sic.isdigit() and 6000 <= int(sic) <= 6799


def _latest_stored_filing(session: Session, instrument_id: int) -> date | None:
    return session.scalar(
        select(func.max(XbrlFact.filed)).where(XbrlFact.instrument_id == instrument_id)
    )


def compute_metric_rows(
    instrument_id: int, rows: list[FinancialRow], *, financial_company: bool
) -> list[dict[str, Any]]:
    """Métricas fundamentales por periodo FY y TTM, contra el mismo periodo un año antes."""
    tables: dict[str, dict[tuple[int, int | None], tuple[date, dict[str, float]]]] = {
        "FY": {},
        "TTM": {},
    }
    for row in rows:
        if row.period_type not in tables:
            continue
        key = (row.fiscal_year, row.fiscal_quarter)
        end, values = tables[row.period_type].setdefault(key, (row.period_end, {}))
        values[row.concept] = row.value

    out: list[dict[str, Any]] = []
    for period_type, table in tables.items():
        for (fy, fq), (end, cur) in table.items():
            prev_entry = table.get((fy - 1, fq))
            prev = prev_entry[1] if prev_entry else None
            metrics = fundamental_metrics(cur, prev, financial_company=financial_company)
            for name, metric in metrics.items():
                out.append(
                    {
                        "instrument_id": instrument_id,
                        "period_type": period_type,
                        "period_end": end,
                        "metric": name,
                        "value": metric.value,
                        "na_reason": metric.na_reason,
                    }
                )

    # CAGR a 3/5/10 años sobre la serie anual, al cierre de cada año fiscal.
    series: dict[str, dict[int, float]] = defaultdict(dict)
    ends: dict[int, date] = {}
    for (fy, _), (end, values) in tables["FY"].items():
        ends[fy] = end
        for concept in CAGR_CONCEPTS:
            if concept in values:
                series[concept][fy] = values[concept]
    for fy, end in ends.items():
        for concept in CAGR_CONCEPTS:
            history = {y: v for y, v in series[concept].items() if y <= fy}
            if fy not in history:
                continue
            for years, metric in cagr_metrics(history).items():
                out.append(
                    {
                        "instrument_id": instrument_id,
                        "period_type": "FY",
                        "period_end": end,
                        "metric": f"{concept}_cagr_{years}y",
                        "value": metric.value,
                        "na_reason": metric.na_reason,
                    }
                )
    return out


def refresh_fundamentals(
    session: Session,
    chain: ProviderChain[FundamentalsProvider],
    instrument: Instrument,
    *,
    force: bool = False,
) -> FundamentalsRefresh:
    if instrument.cik is None:
        freshness.mark_failure(
            session, instrument.id, DATASET, "sin CIK: el ticker no está en el catálogo de la SEC"
        )
        return FundamentalsRefresh(instrument.id, "no_cik")
    cik = instrument.cik

    try:
        subs_result = chain.run(lambda p: p.get_submissions(cik, instrument_id=instrument.id))
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, instrument.id, DATASET, str(exc))
        raise
    subs = subs_result.value
    filer_type = subs.filer_type
    upsert(
        session,
        CompanyProfile,
        [
            {
                "instrument_id": instrument.id,
                "sic": subs.sic,
                "sic_description": subs.sic_description,
                "website": subs.website,
                "fiscal_year_end": subs.fiscal_year_end,
                "filer_type": filer_type,
                "source": subs_result.provider,
            }
        ],
        update_columns=[
            "sic",
            "sic_description",
            "website",
            "fiscal_year_end",
            "filer_type",
            "source",
        ],
    )
    if instrument.name is None:
        instrument.name = subs.name
    if instrument.exchange is None and subs.exchanges:
        instrument.exchange = subs.exchanges[0]

    if filer_type in FOREIGN_FILERS:
        freshness.mark_success(session, instrument.id, DATASET, subs_result.provider)
        return FundamentalsRefresh(instrument.id, "foreign", filer_type)

    latest = subs.latest_periodic_filing()
    stored = _latest_stored_filing(session, instrument.id)
    if not force and stored is not None and (latest is None or latest.filing_date <= stored):
        freshness.mark_success(session, instrument.id, DATASET, subs_result.provider)
        return FundamentalsRefresh(instrument.id, "unchanged", filer_type)

    try:
        facts_result = chain.run(lambda p: p.get_company_facts(cik, instrument_id=instrument.id))
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, instrument.id, DATASET, str(exc))
        raise
    splits = [
        (d, v)
        for d, v in session.execute(
            select(CorporateAction.date, CorporateAction.value).where(
                CorporateAction.instrument_id == instrument.id, CorporateAction.type == "split"
            )
        )
    ]
    result = normalize(facts_result.value, subs.fiscal_year_end, splits=splits)
    source = facts_result.provider

    upsert(
        session,
        XbrlFact,
        [
            {
                "instrument_id": instrument.id,
                "taxonomy": s.taxonomy,
                "tag": s.tag,
                "unit": s.unit,
                "period_start": s.fact.start,
                "period_end": s.fact.end,
                "accession": s.fact.accn,
                "value": s.fact.val,
                "form": s.fact.form,
                "filed": s.fact.filed,
                "fy": s.fact.fy,
                "fp": s.fact.fp,
                "frame": s.fact.frame,
            }
            for s in result.facts
        ],
        constraint="uq_xbrl_facts_natural_key",
    )

    # Reemplazo completo: las reexpresiones pueden cambiar valores y periodos derivados.
    session.execute(delete(Financial).where(Financial.instrument_id == instrument.id))
    upsert(
        session,
        Financial,
        [
            {
                "instrument_id": instrument.id,
                "period_type": r.period_type,
                "period_end": r.period_end,
                "concept": r.concept,
                "period_start": r.period_start,
                "fiscal_year": r.fiscal_year,
                "fiscal_quarter": r.fiscal_quarter,
                "value": r.value,
                "source_tag": r.source_tag,
                "derived": r.derived,
                "filed": r.filed,
                "source": source,
            }
            for r in result.rows
        ],
    )
    metric_rows = compute_metric_rows(
        instrument.id, result.rows, financial_company=is_financial_company(subs.sic)
    )
    session.execute(
        delete(FundamentalMetric).where(FundamentalMetric.instrument_id == instrument.id)
    )
    upsert(session, FundamentalMetric, metric_rows)

    freshness.record_issues(session, instrument.id, DATASET, result.issues)
    freshness.mark_success(session, instrument.id, DATASET, source)
    return FundamentalsRefresh(
        instrument.id,
        "updated",
        filer_type,
        rows=len(result.rows),
        metrics=len(metric_rows),
        issues=result.issues,
    )
