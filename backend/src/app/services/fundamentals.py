"""Carga y normalización de fundamentales desde la SEC (PLAN.md 3.3, 3.5 y 3.7).

1. `submissions`: perfil (SIC, cierre fiscal, tipo de filer) y último 10-K/10-Q.
2. Emisores 20-F/40-F: fundamentales no disponibles (PLAN.md 3.9); se detiene aquí.
3. `companyfacts` solo si hay un filing más reciente que el último procesado (o `force`),
   junto con el de los CIKs anteriores de la empresa (`predecessors.yaml`).
4. Normaliza → `xbrl_facts`, `financials`, `fundamental_metrics` (FY y TTM) y `scores` (FY).

`renormalize` repite el paso 4 con las respuestas crudas guardadas, sin llamar a la SEC.
`renormalize_if_stale` lo hace solo cuando cambió el mapa de conceptos o el cálculo (cada
perfil guarda la versión con la que se normalizó), así que actualizar la app no requiere
`make renormalize`.
"""

import gzip
import hashlib
import json
import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from sqlalchemy import delete, exists, func, select
from sqlalchemy.orm import Session

from app.analytics.ratios import cagr_metrics, fundamental_metrics
from app.db.models import (
    CompanyProfile,
    CorporateAction,
    DataFreshness,
    DataIssue,
    Financial,
    FundamentalMetric,
    Instrument,
    RawResponse,
    Score,
    XbrlFact,
)
from app.db.upsert import upsert
from app.normalization.xbrl import (
    CONCEPTS_FILE,
    FinancialRow,
    merge_company_facts,
    normalize,
)
from app.providers.base import AllProvidersFailed, ChainResult, ProviderChain
from app.providers.registry import FundamentalsProvider
from app.providers.schemas import CompanyFacts, CompanySubmissions
from app.providers.sec_edgar import parse_company_facts
from app.services import freshness
from app.services.quality import Issue
from app.services.readers import load_prices
from app.services.scores import compute_score_rows, is_financial_company, years_from_rows

log = logging.getLogger(__name__)

DATASET = "fundamentals"
FOREIGN_FILERS = frozenset({"20-F", "40-F"})
CAGR_CONCEPTS = ("revenue", "eps_diluted", "fcf", "dividends_per_share")
PREDECESSORS_FILE = Path(__file__).resolve().parents[1] / "normalization" / "predecessors.yaml"
# Un 8-K12B más viejo que esto ya no deja huecos en la ventana de 5 años de la ficha.
SUCCESSOR_LOOKBACK = timedelta(days=3 * 365)
RAW_SCAN_LIMIT = 10
# Sube con cada cambio de la normalización o de las métricas que se guardan (no hace falta
# cuando solo cambian los YAML: su contenido ya entra en la versión).
NORMALIZATION_CODE_VERSION = 3

Status = Literal["updated", "unchanged", "foreign", "no_cik"]


@dataclass
class FundamentalsRefresh:
    instrument_id: int
    status: Status
    filer_type: str | None = None
    rows: int = 0
    metrics: int = 0
    issues: list[Issue] = field(default_factory=list)


@lru_cache
def load_predecessors(path: Path = PREDECESSORS_FILE) -> dict[int, tuple[int, ...]]:
    """CIK actual → CIKs anteriores de la misma empresa (`predecessors.yaml`)."""
    data: Any = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: se esperaba un mapa CIK → [CIKs anteriores]")
    return {int(k): tuple(int(c) for c in v or []) for k, v in data.items()}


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


def _fetch_company_facts(
    chain: ProviderChain[FundamentalsProvider], cik: int, instrument_id: int
) -> ChainResult[CompanyFacts]:
    return chain.run(lambda p: p.get_company_facts(cik, instrument_id=instrument_id))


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

    previous_ciks = load_predecessors().get(cik, ())

    try:
        facts_result = _fetch_company_facts(chain, cik, instrument.id)
        previous = [_fetch_company_facts(chain, c, instrument.id).value for c in previous_ciks]
    except AllProvidersFailed as exc:
        freshness.mark_failure(session, instrument.id, DATASET, str(exc))
        raise
    successor = _successor_issue(subs, mapped=bool(previous_ciks))
    if successor is not None:
        log.warning("emisora sucesora sin CIK anterior", extra={"cik": cik, **successor.details})
    return _store_normalized(
        session,
        instrument,
        merge_company_facts(facts_result.value, previous),
        fiscal_year_end=subs.fiscal_year_end,
        sic=subs.sic,
        filer_type=filer_type,
        source=facts_result.provider,
        extra_issues=[successor] if successor else [],
    )


def _successor_issue(subs: CompanySubmissions, *, mapped: bool) -> Issue | None:
    """Un 8-K12B reciente indica que la empresa cambió de CIK y su historial quedó en otro."""
    if mapped or not subs.filings:
        return None
    newest = max(f.filing_date for f in subs.filings)
    notices = [
        f
        for f in subs.filings
        if f.form == "8-K12B" and f.filing_date >= newest - SUCCESSOR_LOOKBACK
    ]
    if not notices:
        return None
    return Issue(
        "emisora_sucesora",
        {
            "filed": max(f.filing_date for f in notices).isoformat(),
            "detail": "la empresa cambió de CIK; agrega el anterior en predecessors.yaml",
        },
    )


def _store_normalized(
    session: Session,
    instrument: Instrument,
    facts: CompanyFacts,
    *,
    fiscal_year_end: str | None,
    sic: str | None,
    filer_type: str | None,
    source: str,
    extra_issues: Sequence[Issue] = (),
) -> FundamentalsRefresh:
    """Normaliza y reemplaza `financials` y `fundamental_metrics` del instrumento."""
    splits = [
        (d, v)
        for d, v in session.execute(
            select(CorporateAction.date, CorporateAction.value).where(
                CorporateAction.instrument_id == instrument.id, CorporateAction.type == "split"
            )
        )
    ]
    result = normalize(facts, fiscal_year_end, splits=splits)
    issues = [*result.issues, *extra_issues]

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
        instrument.id, result.rows, financial_company=is_financial_company(sic)
    )
    session.execute(
        delete(FundamentalMetric).where(FundamentalMetric.instrument_id == instrument.id)
    )
    upsert(session, FundamentalMetric, metric_rows)
    session.execute(delete(Score).where(Score.instrument_id == instrument.id))
    upsert(
        session,
        Score,
        compute_score_rows(
            instrument.id,
            years_from_rows(result.rows),
            load_prices(session, instrument.id),
            sic=sic,
            financial_company=is_financial_company(sic),
        ),
    )

    profile = session.get(CompanyProfile, instrument.id)
    if profile is not None:
        profile.normalization_version = normalization_version()

    # Cada normalización revisa el historial completo: los avisos anteriores se reemplazan.
    freshness.resolve_issues(session, instrument.id, DATASET)
    freshness.record_issues(session, instrument.id, DATASET, issues)
    freshness.mark_success(session, instrument.id, DATASET, source)
    return FundamentalsRefresh(
        instrument.id,
        "updated",
        filer_type,
        rows=len(result.rows),
        metrics=len(metric_rows),
        issues=issues,
    )


def purge_fundamentals(session: Session, instrument_id: int) -> None:
    """Borra perfil y fundamentales de un instrumento que resultó ser ETF o fondo.

    Ej. IAU (fideicomiso de oro) presenta 10-K, pero sus "estados financieros" no describen un
    negocio. Todo se puede volver a descargar si el tipo cambia de nuevo.
    """
    for model in (XbrlFact, Financial, FundamentalMetric, Score, CompanyProfile):
        session.execute(delete(model).where(model.instrument_id == instrument_id))
    session.execute(
        delete(DataFreshness).where(
            DataFreshness.instrument_id == instrument_id, DataFreshness.dataset == DATASET
        )
    )
    session.execute(
        delete(DataIssue).where(
            DataIssue.instrument_id == instrument_id, DataIssue.dataset == DATASET
        )
    )


# --- Reprocesar sin descargar ------------------------------------------------------------


class NoRawData(Exception):
    """No hay respuestas crudas de `companyfacts` guardadas para reprocesar."""


def raw_company_facts(
    session: Session, instrument_id: int, ciks: set[int]
) -> dict[int, CompanyFacts]:
    """Última respuesta cruda de `companyfacts` de cada CIK pedido."""
    found: dict[int, CompanyFacts] = {}
    payloads = session.scalars(
        select(RawResponse.payload)
        .where(
            RawResponse.instrument_id == instrument_id,
            RawResponse.provider == "sec_edgar",
            RawResponse.endpoint == "companyfacts",
        )
        .order_by(RawResponse.fetched_at.desc())
        .limit(RAW_SCAN_LIMIT)
    )
    for payload in payloads:
        facts = parse_company_facts(json.loads(gzip.decompress(payload)))
        if facts.cik in ciks and facts.cik not in found:
            found[facts.cik] = facts
        if found.keys() == ciks:
            break
    return found


def renormalize(
    session: Session,
    instrument: Instrument,
    chain: ProviderChain[FundamentalsProvider] | None = None,
) -> FundamentalsRefresh:
    """Vuelve a normalizar con las respuestas crudas guardadas, sin pedir de nuevo a la SEC.

    Sirve después de cambiar `concepts.yaml`, `predecessors.yaml` o la normalización. Si
    falta la respuesta de algún CIK (por ejemplo, un predecesor recién agregado al mapa) y
    hay `chain`, solo descarga esa.
    """
    profile = session.get(CompanyProfile, instrument.id)
    if instrument.cik is None or profile is None:
        raise NoRawData(f"{instrument.symbol}: sin CIK o sin perfil de la SEC")
    if profile.filer_type in FOREIGN_FILERS:
        return FundamentalsRefresh(instrument.id, "foreign", profile.filer_type)

    cik = instrument.cik
    wanted = (cik, *load_predecessors().get(cik, ()))
    raw = raw_company_facts(session, instrument.id, set(wanted))
    for target in wanted:
        if target in raw:
            continue
        if chain is None:
            raise NoRawData(f"{instrument.symbol}: no hay companyfacts guardado del CIK {target}")
        raw[target] = _fetch_company_facts(chain, target, instrument.id).value
    return _store_normalized(
        session,
        instrument,
        merge_company_facts(raw[cik], [raw[c] for c in wanted[1:]]),
        fiscal_year_end=profile.fiscal_year_end,
        sic=profile.sic,
        filer_type=profile.filer_type,
        source=profile.source,
    )


@lru_cache
def normalization_version() -> str:
    """Huella del código de normalización y de los mapas `concepts.yaml` y `predecessors.yaml`."""
    digest = hashlib.sha256(f"v{NORMALIZATION_CODE_VERSION}".encode())
    for path in (CONCEPTS_FILE, PREDECESSORS_FILE):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def renormalize_if_stale(
    session: Session,
    instrument: Instrument,
    chain: ProviderChain[FundamentalsProvider] | None = None,
) -> bool:
    """Repite la normalización si se hizo con otra versión. Devuelve `True` si la repitió.

    Sin `chain` solo usa respuestas guardadas (para el snapshot, que no llama a proveedores);
    con `chain`, si falta la respuesta cruda la vuelve a descargar.
    """
    if instrument.type == "etf":
        return False
    profile = session.get(CompanyProfile, instrument.id)
    if profile is None or profile.filer_type in FOREIGN_FILERS:
        return False
    if profile.normalization_version == normalization_version():
        return False
    if not session.scalar(select(exists().where(Financial.instrument_id == instrument.id))):
        return False
    try:
        renormalize(session, instrument, chain)
    except NoRawData:
        if chain is None:
            log.warning(
                "sin respuesta cruda para renormalizar", extra={"symbol": instrument.symbol}
            )
            return False
        refresh_fundamentals(session, chain, instrument, force=True)
    log.info("fundamentales renormalizados", extra={"symbol": instrument.symbol})
    return True
