"""Fundamentales point-in-time (PLAN.md 1.2 y 3.3).

Para el backtesting importa lo que se sabía en cada fecha, no lo que se sabe hoy: un 10-Q no se
conoce antes de presentarse, y una reexpresión de 2024 no debe cambiar la decisión de 2022.
`companyfacts` trae cada hecho con su fecha de presentación (`filed`), así que el estado de
cada fecha se reconstruye normalizando solo los hechos presentados hasta ese día.

- Un estado por fecha de presentación de un 10-K/10-Q (o enmienda), con lo que el snapshot toma
  de los fundamentales (`FundamentalInputs`). Se guarda en `fundamentals_pit`.
- Se usa a partir de la sesión siguiente a su fecha (`inputs_on`): la SEC no da la hora y un
  filing presentado después del cierre no se pudo usar ese día.
- EPS, DPS y acciones quedan en la base de acciones de hoy (splits), igual que los precios
  guardados, así que los múltiplos de cualquier fecha salen en la misma base.
- `refresh` calcula solo las fechas que faltan, o todas si cambió la normalización.
"""

import bisect
import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.analytics.ratios import Metric
from app.db.models import CompanyProfile, CorporateAction, FundamentalsPit, Instrument
from app.db.upsert import upsert
from app.normalization.xbrl import (
    PERIODIC_FORMS,
    TAXONOMY,
    FinancialRow,
    merge_company_facts,
    normalize,
)
from app.providers.schemas import CompanyFacts
from app.services.fundamentals import (
    FOREIGN_FILERS,
    compute_metric_rows,
    load_predecessors,
    normalization_version,
    raw_company_facts,
)
from app.services.readers import FinancialTable, Period, StoredMetric
from app.services.scores import (
    BENEISH,
    PIOTROSKI,
    compute_score_rows,
    is_financial_company,
    years_from_rows,
)
from app.services.snapshot import STABILITY_MIN_YEARS, FundamentalInputs

# Sube cuando cambia lo que se guarda en cada estado.
PIT_CODE_VERSION = 2  # 2: M-Score de Beneish (3.4)
# Años fiscales cuyo margen operativo se guarda (los que usa la estabilidad del snapshot).
MARGIN_YEARS = 5
assert MARGIN_YEARS >= STABILITY_MIN_YEARS


def pit_version(splits: Sequence[tuple[date, float]] = ()) -> str:
    """Huella de la normalización y de los splits conocidos: si cambia, se recalcula todo.

    Los splits cuentan porque EPS, DPS y acciones se guardan en la base de acciones de hoy.
    """
    digest = hashlib.sha256(repr(sorted(splits)).encode()).hexdigest()[:8]
    return f"{normalization_version()}:pit{PIT_CODE_VERSION}:{digest}"


def _splits(session: Session, instrument_id: int) -> list[tuple[date, float]]:
    rows = session.execute(
        select(CorporateAction.date, CorporateAction.value).where(
            CorporateAction.instrument_id == instrument_id, CorporateAction.type == "split"
        )
    )
    return [(day, float(value)) for day, value in rows]


def filing_dates(facts: CompanyFacts) -> list[date]:
    """Fechas de presentación de 10-K/10-Q (y enmiendas) con hechos us-gaap."""
    return sorted(
        {
            f.filed
            for units in facts.facts.get(TAXONOMY, {}).values()
            for items in units.values()
            for f in items
            if f.form in PERIODIC_FORMS
        }
    )


def facts_until(facts: CompanyFacts, day: date) -> CompanyFacts:
    """Los hechos presentados hasta `day`, inclusive."""
    kept = {
        taxonomy: {
            tag: {unit: [f for f in items if f.filed <= day] for unit, items in units.items()}
            for tag, units in tags.items()
        }
        for taxonomy, tags in facts.facts.items()
    }
    return facts.model_copy(update={"facts": kept})


# --- Estado de una fecha -----------------------------------------------------------------


def _metric(row: dict[str, Any]) -> list[Any]:
    return [row["value"], row["na_reason"]]


def build_state(
    rows: Sequence[FinancialRow], *, sic: str | None, instrument_id: int = 0
) -> dict[str, Any] | None:
    """Lo que el snapshot necesita de unas filas normalizadas; `None` si todavía no hay TTM."""
    ttm_rows = [r for r in rows if r.period_type == "TTM"]
    if not ttm_rows:
        return None
    end = max(r.period_end for r in ttm_rows)
    latest = [r for r in ttm_rows if r.period_end == end]
    filed = [r.filed for r in latest if r.filed is not None]
    starts = [r.period_start for r in latest if r.period_start is not None]
    financial = is_financial_company(sic)

    metric_rows = compute_metric_rows(instrument_id, list(rows), financial_company=financial)
    metrics_ttm = {
        m["metric"]: _metric(m)
        for m in metric_rows
        if m["period_type"] == "TTM" and m["period_end"] == end
    }
    fy_ends = sorted({m["period_end"] for m in metric_rows if m["period_type"] == "FY"})
    fy: list[dict[str, Any]] = []
    for fy_end in fy_ends[-MARGIN_YEARS:]:
        # Del último año van todas; de los anteriores, solo el margen operativo.
        last = fy_end == fy_ends[-1]
        kept = {
            m["metric"]: _metric(m)
            for m in metric_rows
            if m["period_type"] == "FY"
            and m["period_end"] == fy_end
            and (last or m["metric"] == "operating_margin")
        }
        fy.append({"period_end": fy_end.isoformat(), "metrics": kept})

    scores = compute_score_rows(
        instrument_id,
        years_from_rows(list(rows)),
        pd.DataFrame(),
        sic=sic,
        financial_company=financial,
    )

    def last_score(kind: str) -> list[Any] | None:
        rows = sorted((s for s in scores if s["score"] == kind), key=lambda s: s["period_end"])
        return [rows[-1]["value"], rows[-1]["details"].get("na_reason")] if rows else None

    return {
        "ttm": {
            "period_end": end.isoformat(),
            "period_start": min(starts).isoformat() if starts else None,
            "fiscal_year": latest[0].fiscal_year,
            "fiscal_quarter": latest[0].fiscal_quarter,
            "filed": max(filed).isoformat() if filed else None,
            "values": {r.concept: r.value for r in latest},
        },
        "metrics_ttm": metrics_ttm,
        "fy": fy,
        "piotroski": last_score(PIOTROSKI),
        "beneish": last_score(BENEISH),
    }


def inputs_from_state(state: dict[str, Any]) -> FundamentalInputs:
    """Reconstruye los insumos del snapshot desde un estado guardado."""
    ttm = state["ttm"]
    end = date.fromisoformat(ttm["period_end"])
    period = Period(
        period_end=end,
        period_start=date.fromisoformat(ttm["period_start"]) if ttm["period_start"] else None,
        fiscal_year=ttm["fiscal_year"],
        fiscal_quarter=ttm["fiscal_quarter"],
        filed=date.fromisoformat(ttm["filed"]) if ttm["filed"] else None,
    )
    table = FinancialTable(periods=[period], values={end: dict(ttm["values"])}, derived={})
    metrics_ttm = {end: {k: StoredMetric(v, na) for k, (v, na) in state["metrics_ttm"].items()}}
    metrics_fy = {
        date.fromisoformat(item["period_end"]): {
            k: StoredMetric(v, na) for k, (v, na) in item["metrics"].items()
        }
        for item in state["fy"]
    }

    def score(key: str) -> Metric:
        stored = state.get(key)
        return Metric(stored[0], stored[1]) if stored else Metric.na("faltan datos")

    return FundamentalInputs(
        ttm=table,
        metrics_ttm=metrics_ttm,
        metrics_fy=metrics_fy,
        piotroski=score("piotroski"),
        beneish=score("beneish"),
    )


# --- Guardado y lectura ------------------------------------------------------------------


@dataclass(frozen=True)
class PitRefresh:
    computed: int
    reason: str | None = None  # por qué no hay estados (ETF, 20-F, sin respuesta guardada)


def _stored_facts(session: Session, inst: Instrument) -> CompanyFacts | None:
    """`companyfacts` guardado del CIK y de sus CIKs anteriores, ya unidos."""
    assert inst.cik is not None
    wanted = (inst.cik, *load_predecessors().get(inst.cik, ()))
    raw = raw_company_facts(session, inst.id, set(wanted))
    if inst.cik not in raw:
        return None
    return merge_company_facts(raw[inst.cik], [raw[c] for c in wanted[1:] if c in raw])


def no_fundamentals_reason(session: Session, inst: Instrument) -> str | None:
    if inst.type == "etf":
        return "Los ETF no tienen estados financieros"
    profile = session.get(CompanyProfile, inst.id)
    if inst.cik is None or profile is None:
        return "sin estados financieros de la SEC"
    if profile.filer_type in FOREIGN_FILERS:
        return f"no disponibles (reporta {profile.filer_type})"
    return None


def refresh(session: Session, inst: Instrument) -> PitRefresh:
    """Calcula los estados que faltan (o todos, si cambió la normalización). No hace commit."""
    reason = no_fundamentals_reason(session, inst)
    if reason is not None:
        return PitRefresh(0, reason)
    facts = _stored_facts(session, inst)
    if facts is None:
        return PitRefresh(0, "sin respuesta de la SEC guardada")
    profile = session.get(CompanyProfile, inst.id)
    assert profile is not None
    splits = _splits(session, inst.id)
    version = pit_version(splits)
    dates = filing_dates(facts)
    current = dict(
        session.execute(
            select(FundamentalsPit.filed, FundamentalsPit.version).where(
                FundamentalsPit.instrument_id == inst.id
            )
        ).all()
    )
    known = set(dates)
    gone = [d for d in current if d not in known]
    if gone:
        session.execute(
            delete(FundamentalsPit).where(
                FundamentalsPit.instrument_id == inst.id, FundamentalsPit.filed.in_(gone)
            )
        )
    todo = [d for d in dates if current.get(d) != version]
    if not todo:
        return PitRefresh(0)
    rows: list[dict[str, Any]] = []
    for day in todo:
        result = normalize(facts_until(facts, day), profile.fiscal_year_end, splits=splits)
        state = build_state(result.rows, sic=profile.sic, instrument_id=inst.id)
        rows.append(
            {
                "instrument_id": inst.id,
                "filed": day,
                "version": version,
                "period_end": date.fromisoformat(state["ttm"]["period_end"]) if state else None,
                "state": state or {},
            }
        )
    upsert(session, FundamentalsPit, rows)
    return PitRefresh(len(rows))


@dataclass(frozen=True)
class PitState:
    filed: date
    period_end: date | None
    state: dict[str, Any]


class PitHistory:
    """Estados de un instrumento, para consultar el vigente en cada fecha."""

    def __init__(self, states: Sequence[PitState]) -> None:
        self.states = sorted(states, key=lambda s: s.filed)
        self._filed = [s.filed for s in self.states]
        self._inputs: dict[date, FundamentalInputs | None] = {}

    def __bool__(self) -> bool:
        return bool(self.states)

    def state_on(self, day: date) -> PitState | None:
        """Último estado presentado antes de `day` (se usa desde la sesión siguiente)."""
        i = bisect.bisect_left(self._filed, day)
        return self.states[i - 1] if i > 0 else None

    def inputs_on(self, day: date) -> tuple[FundamentalInputs | None, PitState | None]:
        found = self.state_on(day)
        if found is None:
            return None, None
        if found.filed not in self._inputs:
            self._inputs[found.filed] = inputs_from_state(found.state) if found.state else None
        return self._inputs[found.filed], found


def load_history(session: Session, instrument_id: int) -> PitHistory:
    rows = session.execute(
        select(FundamentalsPit.filed, FundamentalsPit.period_end, FundamentalsPit.state).where(
            FundamentalsPit.instrument_id == instrument_id,
            FundamentalsPit.version == pit_version(_splits(session, instrument_id)),
        )
    ).all()
    return PitHistory([PitState(filed, end, dict(state)) for filed, end, state in rows])
