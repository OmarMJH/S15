"""Normalización de `companyfacts` (XBRL) a estados financieros (PLAN.md 3.5).

Pasos:
1. Filtrar formas 10-K/10-Q (y enmiendas) y las unidades del mapa de conceptos.
2. Para cada (tag, inicio, fin) quedarse con el filing más reciente (enmiendas y reexpresiones).
3. Para cada periodo, usar el primer tag del mapa que tenga valor (prioridad y respaldo).
4. Ubicar cada hecho en su año y trimestre fiscal por sus fechas, nunca por `fy`/`fp`
   (que son del filing: un 10-K trae comparativos de años anteriores).
5. Trimestres: el hecho de 3 meses si existe; si no, acumulado − acumulado anterior
   (el flujo de efectivo de los 10-Q casi siempre viene acumulado). Q4 = anual − 9 meses.
6. TTM: suma de 4 trimestres (flujos y por acción) o último trimestre (saldos y acciones).
7. Conceptos derivados: utilidad bruta, EBITDA, FCF, deuda total (corto + largo plazo, o el
   total reportado si no hay desglose), efectivo + inversiones CP.

Correcciones de errores del emisor detectadas en el spike 0.6: acciones en millones con
unidad `shares` (`_fix_share_scale`) y CIK nuevo tras una reorganización
(`merge_company_facts`, con el mapa `predecessors.yaml`).
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal, cast

import yaml

from app.providers.schemas import CompanyFacts, XbrlFactIn
from app.services.quality import Issue

ConceptType = Literal["flow", "instant", "shares", "per_share"]
PeriodType = Literal["Q", "FY", "TTM"]

UNITS: dict[ConceptType, str] = {
    "flow": "USD",
    "instant": "USD",
    "shares": "shares",
    "per_share": "USD/shares",
}
PERIODIC_FORMS = frozenset({"10-K", "10-Q", "10-K/A", "10-Q/A"})
TAXONOMY = "us-gaap"
CONCEPTS_FILE = Path(__file__).with_name("concepts.yaml")
DAYS_PER_MONTH = 30.44
# Tolerancia para años de 52/53 semanas (el cierre se mueve unos días cada año).
FYE_TOLERANCE = timedelta(days=15)
PERIOD_END_TOLERANCE = timedelta(days=7)
KEY_CONCEPTS = ("revenue", "net_income", "total_assets", "operating_cash_flow")
# Totales que deben salir del mismo filing que el activo total (ver `_anchor`).
BALANCE_IDENTITY = frozenset(
    {
        "total_assets",
        "total_liabilities",
        "equity",
        "minority_interest",
        "temporary_equity",
        "liabilities_and_equity",
    }
)
# EPS básico y diluido iguales: no hay dilución y las acciones diluidas son las básicas.
EPS_EQUAL_TOLERANCE = 0.01
AMBIGUOUS_MIN_FACTS = 2
AMBIGUOUS_MIN_SHARE = 0.25
# Acciones reportadas en miles o millones con unidad `shares` (MCD desde el 10-K de 2023).
SHARE_SCALE_FACTORS = (1_000, 1_000_000)
SHARE_SCALE_TOLERANCE = 0.25
MAX_EXAMPLES = 20


# --- Mapa de conceptos -------------------------------------------------------------------


@dataclass(frozen=True)
class ConceptSpec:
    name: str
    type: ConceptType
    tags: tuple[str, ...]
    sum_of: tuple[str, ...] = ()

    @property
    def unit(self) -> str:
        return UNITS[self.type]

    @property
    def all_tags(self) -> tuple[str, ...]:
        return self.tags + self.sum_of


@lru_cache
def load_concepts(path: Path = CONCEPTS_FILE) -> dict[str, ConceptSpec]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    concepts: dict[str, ConceptSpec] = {}
    for name, body in data.items():
        kind = body.get("type")
        if kind not in UNITS:
            raise ValueError(f"{path}: tipo inválido para {name}: {kind!r}")
        concepts[name] = ConceptSpec(
            name=name,
            type=cast(ConceptType, kind),
            tags=tuple(body.get("tags") or ()),
            sum_of=tuple(body.get("sum_of") or ()),
        )
    return concepts


# --- Calendario fiscal -------------------------------------------------------------------


def _safe_date(year: int, month: int, day: int) -> date:
    for d in (day, 30, 29, 28):
        try:
            return date(year, month, d)
        except ValueError:
            continue
    raise ValueError(f"fecha inválida {year}-{month}-{day}")


@dataclass(frozen=True)
class FiscalYearEnd:
    month: int
    day: int

    @classmethod
    def parse(cls, mmdd: str) -> "FiscalYearEnd":
        if len(mmdd) != 4 or not mmdd.isdigit():
            raise ValueError(f"fiscal_year_end inválido: {mmdd!r} (se espera MMDD)")
        return cls(int(mmdd[:2]), int(mmdd[2:]))

    def date_in(self, year: int) -> date:
        return _safe_date(year, self.month, self.day)

    def period(self, end: date) -> tuple[int, int]:
        """Año fiscal (el del cierre, como lo nombran las empresas) y trimestre (1–4)."""
        threshold = end - FYE_TOLERANCE
        year = end.year + 1
        for candidate in (end.year - 1, end.year, end.year + 1):
            if self.date_in(candidate) >= threshold:
                year = candidate
                break
        months = (end - self.date_in(year - 1)).days / DAYS_PER_MONTH
        quarter = min(4, max(1, round(months / 3)))
        return year, quarter


def infer_fiscal_year_end(facts: CompanyFacts) -> FiscalYearEnd | None:
    """Cierre fiscal del 10-K más reciente, si la SEC no lo informa."""
    best: tuple[date, date] | None = None  # (filed, end)
    for units in facts.facts.get(TAXONOMY, {}).values():
        for values in units.values():
            for f in values:
                if f.form.startswith("10-K") and f.start is not None:
                    months = ((f.end - f.start).days + 1) / DAYS_PER_MONTH
                    if 11.5 <= months <= 12.5 and (best is None or (f.filed, f.end) > best):
                        best = (f.filed, f.end)
    return FiscalYearEnd(best[1].month, best[1].day) if best else None


# --- Resultado ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FinancialRow:
    period_type: PeriodType
    period_end: date
    period_start: date | None
    fiscal_year: int
    fiscal_quarter: int | None
    concept: str
    value: float
    source_tag: str | None
    derived: bool
    filed: date | None


@dataclass(frozen=True)
class StoredFact:
    """Hecho XBRL de un tag del mapa, para la tabla `xbrl_facts`."""

    taxonomy: str
    tag: str
    unit: str
    fact: XbrlFactIn


@dataclass
class NormalizationResult:
    rows: list[FinancialRow]
    facts: list[StoredFact]
    issues: list[Issue] = field(default_factory=list)
    fiscal_year_end: FiscalYearEnd | None = None

    def table(self, period_type: PeriodType) -> dict[date, dict[str, float]]:
        """Vista {fin de periodo: {concepto: valor}} para un tipo de periodo."""
        out: dict[date, dict[str, float]] = defaultdict(dict)
        for row in self.rows:
            if row.period_type == period_type:
                out[row.period_end][row.concept] = row.value
        return dict(out)


# --- Selección de valores ----------------------------------------------------------------


@dataclass(frozen=True)
class _Value:
    value: float
    tag: str
    filed: date
    start: date | None
    end: date
    accn: str | None = None


def _latest_by_period(facts: Iterable[XbrlFactIn]) -> dict[tuple[date | None, date], XbrlFactIn]:
    best: dict[tuple[date | None, date], XbrlFactIn] = {}
    for f in facts:
        if f.form not in PERIODIC_FORMS:
            continue
        key = (f.start, f.end)
        current = best.get(key)
        if current is None or (f.filed, f.accn) > (current.filed, current.accn):
            best[key] = f
    return best


def split_factor(filed: date, splits: Sequence[tuple[date, float]]) -> float:
    """Factor de los splits posteriores a la presentación del dato.

    Un filing ya presenta los periodos anteriores ajustados por los splits ocurridos antes de
    su fecha; solo falta ajustar por los posteriores (ej. EPS de 2022 de NVIDIA frente al split
    10:1 de 2024). Un split inverso 1:10 llega como 0.1.
    """
    factor = 1.0
    for split_date, ratio in splits:
        if split_date > filed and ratio > 0:
            factor *= ratio
    return factor


def _anchor(
    facts: Iterable[XbrlFactIn],
    latest: dict[tuple[date | None, date], XbrlFactIn],
    anchors: dict[date, str],
    *,
    strict: bool,
) -> dict[tuple[date | None, date], XbrlFactIn]:
    """Saldos: prefiere el hecho del mismo filing que dio el activo total de esa fecha.

    `strict` (totales de la identidad del balance): si ese filing no trae el concepto en esa
    fecha, no se toma de otro.
    """
    out = {k: f for k, f in latest.items() if not (strict and k[0] is None and k[1] in anchors)}
    for f in facts:
        if f.form in PERIODIC_FORMS and f.start is None and anchors.get(f.end) == f.accn:
            out[(None, f.end)] = f
    return out


def _balance_anchors(facts: CompanyFacts) -> dict[date, str]:
    """Filing del que sale el balance de cada fecha: el más reciente que trae el estado de
    situación completo (activo total y total de pasivo + capital).

    No basta el último que reporta el activo: tablas como los datos trimestrales o el
    resumen de 5 años del 10-K traen solo el activo total (JPM, XOM).
    """
    taxonomy = facts.facts.get(TAXONOMY, {})

    def filings(tag: str) -> dict[date, set[tuple[date, str]]]:
        out: dict[date, set[tuple[date, str]]] = defaultdict(set)
        for f in taxonomy.get(tag, {}).get("USD", []):
            if f.form in PERIODIC_FORMS and f.start is None:
                out[f.end].add((f.filed, f.accn))
        return out

    assets, totals = filings("Assets"), filings("LiabilitiesAndStockholdersEquity")
    return {end: max(found & totals.get(end, set()) or found)[1] for end, found in assets.items()}


def _select(
    spec: ConceptSpec,
    facts: CompanyFacts,
    splits: Sequence[tuple[date, float]] = (),
    anchors: dict[date, str] | None = None,
    *,
    strict: bool = False,
) -> dict[tuple[date | None, date], _Value]:
    """Un valor por periodo: el del tag de mayor prioridad; si no hay, la suma de `sum_of`.

    Los valores por acción y los conteos de acciones se ajustan por splits posteriores.
    `anchors` (fin → accession del activo total) arma cada balance con un solo filing: si
    un filing posterior reexpresó solo el capital (MSFT con ASC 606), mezclarlo con el
    activo y el pasivo originales daría un balance que no cuadra.
    """
    taxonomy = facts.facts.get(TAXONOMY, {})
    by_tag = {}
    for tag in spec.all_tags:
        raw = taxonomy.get(tag, {}).get(spec.unit, [])
        latest = _latest_by_period(raw)
        by_tag[tag] = _anchor(raw, latest, anchors, strict=strict) if anchors else latest

    def adjusted(f: XbrlFactIn) -> float:
        if not splits or spec.type not in ("per_share", "shares"):
            return f.val
        factor = split_factor(f.filed, splits)
        return f.val / factor if spec.type == "per_share" else f.val * factor

    selected: dict[tuple[date | None, date], _Value] = {}
    for tag in spec.tags:
        for key, f in by_tag[tag].items():
            if key not in selected:
                selected[key] = _Value(adjusted(f), tag, f.filed, f.start, f.end, f.accn)
    if spec.sum_of:
        keys = {k for tag in spec.sum_of for k in by_tag[tag]} - set(selected)
        for key in keys:
            parts = [(tag, by_tag[tag][key]) for tag in spec.sum_of if key in by_tag[tag]]
            selected[key] = _Value(
                value=sum(f.val for _, f in parts),
                tag="+".join(tag for tag, _ in parts),
                filed=max(f.filed for _, f in parts),
                start=key[0],
                end=key[1],
            )
    return selected


def _fix_share_scale(selected: dict[str, dict[tuple[date | None, date], _Value]]) -> list[str]:
    """Corrige acciones promedio reportadas en miles o millones con unidad `shares`.

    Referencia: utilidad neta ÷ EPS del mismo periodo. Si las acciones resultan ~10³ o ~10⁶
    veces menores, se multiplican por ese factor. Devuelve los periodos corregidos.
    """
    income = selected.get("net_income", {})
    fixed: list[str] = []
    for shares_name, eps_name in (("diluted_shares", "eps_diluted"), ("basic_shares", "eps_basic")):
        shares, eps = selected.get(shares_name, {}), selected.get(eps_name, {})
        for key, v in list(shares.items()):
            ni, per_share = income.get(key), eps.get(key)
            if ni is None or per_share is None or v.value <= 0 or per_share.value == 0:
                continue
            implied = ni.value / per_share.value
            for factor in SHARE_SCALE_FACTORS:
                if abs(implied / (v.value * factor) - 1) <= SHARE_SCALE_TOLERANCE:
                    shares[key] = replace(v, value=v.value * factor, tag=f"{v.tag} ×{factor:,}")
                    months = f" ({_months(key[0], key[1])} m)" if key[0] else ""
                    fixed.append(f"{shares_name} {key[1].isoformat()}{months}")
                    break
    return sorted(fixed)


def merge_company_facts(primary: CompanyFacts, previous: Sequence[CompanyFacts]) -> CompanyFacts:
    """Agrega los hechos de CIKs anteriores de la misma empresa (reorganización como holding).

    En un periodo que reportan ambos gana el filing más reciente (`_latest_by_period`), que es
    el de la empresa actual.
    """
    merged = {
        taxonomy: {
            tag: {unit: list(values) for unit, values in units.items()}
            for tag, units in tags.items()
        }
        for taxonomy, tags in primary.facts.items()
    }
    for other in previous:
        for taxonomy, tags in other.facts.items():
            for tag, units in tags.items():
                for unit, values in units.items():
                    merged.setdefault(taxonomy, {}).setdefault(tag, {}).setdefault(unit, []).extend(
                        values
                    )
    return primary.model_copy(update={"facts": merged})


def _months(start: date, end: date) -> int:
    return round(((end - start).days + 1) / DAYS_PER_MONTH)


# --- Construcción de periodos ------------------------------------------------------------


@dataclass(frozen=True)
class _Quarter:
    value: float
    tag: str | None
    derived: bool
    filed: date | None
    start: date | None


class _Calendar:
    """Fecha de cierre canónica de cada (año fiscal, trimestre), común a todos los conceptos."""

    def __init__(self, fye: FiscalYearEnd, ends: Iterable[date]) -> None:
        self.fye = fye
        counts: dict[tuple[int, int], Counter[date]] = defaultdict(Counter)
        for end in ends:
            counts[fye.period(end)][end] += 1
        self.ends: dict[tuple[int, int], date] = {}
        self.ambiguous: list[tuple[int, int]] = []
        for key, counter in counts.items():
            ranked = sorted(counter.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
            top, top_count = ranked[0]
            self.ends[key] = top
            # Un hecho suelto con otra fecha (ej. declaración de dividendos) se ignora en
            # `locate`; solo es ambiguo si la otra fecha tiene peso.
            threshold = max(AMBIGUOUS_MIN_FACTS, top_count * AMBIGUOUS_MIN_SHARE)
            if any(abs((d - top).days) > 20 and n >= threshold for d, n in ranked[1:]):
                self.ambiguous.append(key)

    def locate(self, end: date) -> tuple[int, int] | None:
        """(año, trimestre) si `end` coincide con el cierre canónico de ese periodo."""
        key = self.fye.period(end)
        canonical = self.ends.get(key)
        if canonical is None or abs(end - canonical) <= PERIOD_END_TOLERANCE:
            return key
        return None

    def end_of(self, key: tuple[int, int]) -> date | None:
        return self.ends.get(key)


def _previous(key: tuple[int, int]) -> tuple[int, int]:
    fy, q = key
    return (fy, q - 1) if q > 1 else (fy - 1, 4)


def _duration_periods(
    spec: ConceptSpec, values: dict[tuple[date | None, date], _Value], cal: _Calendar
) -> tuple[dict[tuple[int, int], _Quarter], dict[int, _Value]]:
    """Trimestres (directos o derivados de acumulados) y años fiscales de un concepto."""
    direct: dict[tuple[int, int], _Value] = {}
    ytd: dict[tuple[int, int], _Value] = {}
    annual: dict[int, _Value] = {}
    for (start, end), v in values.items():
        if start is None:
            continue
        key = cal.locate(end)
        if key is None:
            continue
        months = _months(start, end)
        fy, q = key
        if months == 3:
            direct[key] = v
        if months == 3 * q:
            ytd[key] = v
            if q == 4:
                annual[fy] = v

    # Las acciones son promedios: el acumulado de q trimestres equivale a q · promedio.
    def cumulative(key: tuple[int, int]) -> float | None:
        v = ytd.get(key)
        if v is None:
            return None
        return v.value * key[1] if spec.type == "shares" else v.value

    quarters: dict[tuple[int, int], _Quarter] = {}
    for fy in sorted({k[0] for k in (*direct, *ytd)}):
        for q in range(1, 5):
            key = (fy, q)
            if key in direct:
                d = direct[key]
                quarters[key] = _Quarter(d.value, d.tag, False, d.filed, d.start)
                continue
            cum = cumulative(key)
            if cum is None or q == 1:
                continue
            prev_cum = cumulative((fy, q - 1))
            prior = [quarters.get((fy, i)) for i in range(1, q)]
            if prev_cum is not None:
                value = cum - prev_cum
            elif all(p is not None for p in prior):
                value = cum - sum(p.value for p in prior if p is not None)
            else:
                continue
            source = ytd[key]
            prev_end = cal.end_of((fy, q - 1))
            quarters[key] = _Quarter(
                value=value,
                tag=source.tag,
                derived=True,
                filed=source.filed,
                start=prev_end + timedelta(days=1) if prev_end else None,
            )
    return quarters, annual


def _instant_periods(
    values: dict[tuple[date | None, date], _Value], cal: _Calendar
) -> dict[tuple[int, int], _Value]:
    out: dict[tuple[int, int], _Value] = {}
    for (start, end), v in values.items():
        if start is not None:
            continue
        key = cal.locate(end)
        if key is not None and (key not in out or v.filed > out[key].filed):
            out[key] = v
    return out


def _period_rows(
    spec: ConceptSpec, values: dict[tuple[date | None, date], _Value], cal: _Calendar
) -> list[FinancialRow]:
    rows: list[FinancialRow] = []

    def end_for(key: tuple[int, int], fallback: date) -> date:
        return cal.end_of(key) or fallback

    if spec.type == "instant":
        instants = _instant_periods(values, cal)
        for (fy, q), v in instants.items():
            end = end_for((fy, q), v.end)
            rows.append(
                FinancialRow("Q", end, None, fy, q, spec.name, v.value, v.tag, False, v.filed)
            )
            if q == 4:
                rows.append(
                    FinancialRow(
                        "FY", end, None, fy, None, spec.name, v.value, v.tag, False, v.filed
                    )
                )
            rows.append(
                FinancialRow("TTM", end, None, fy, q, spec.name, v.value, v.tag, False, v.filed)
            )
        return rows

    quarters, annual = _duration_periods(spec, values, cal)
    for (fy, q), qv in quarters.items():
        q_end = cal.end_of((fy, q))
        if q_end is None:
            continue
        rows.append(
            FinancialRow(
                "Q", q_end, qv.start, fy, q, spec.name, qv.value, qv.tag, qv.derived, qv.filed
            )
        )
    for fy, av in annual.items():
        rows.append(
            FinancialRow(
                "FY",
                end_for((fy, 4), av.end),
                av.start,
                fy,
                None,
                spec.name,
                av.value,
                av.tag,
                False,
                av.filed,
            )
        )

    # TTM
    for key, qv in quarters.items():
        ttm_end = cal.end_of(key)
        if ttm_end is None:
            continue
        if spec.type == "shares":
            rows.append(
                FinancialRow(
                    "TTM",
                    ttm_end,
                    qv.start,
                    key[0],
                    key[1],
                    spec.name,
                    qv.value,
                    qv.tag,
                    qv.derived,
                    qv.filed,
                )
            )
            continue
        chain = [key]
        for _ in range(3):
            chain.append(_previous(chain[-1]))
        parts = [quarters.get(k) for k in chain]
        if any(p is None for p in parts):
            continue
        present = [p for p in parts if p is not None]
        filed_dates = [p.filed for p in present if p.filed is not None]
        rows.append(
            FinancialRow(
                "TTM",
                ttm_end,
                present[-1].start,
                key[0],
                key[1],
                spec.name,
                sum(p.value for p in present),
                qv.tag,
                any(p.derived for p in present),
                max(filed_dates) if filed_dates else None,
            )
        )
    return rows


# --- Conceptos derivados -----------------------------------------------------------------


DEBT_CONCEPTS = ("long_term_debt", "short_term_debt", "debt_total_reported")


def _derive(rows: list[FinancialRow]) -> list[FinancialRow]:
    """Agrega conceptos derivados por periodo cuando la empresa no los reporta."""
    groups: dict[tuple[str, date], dict[str, FinancialRow]] = defaultdict(dict)
    for row in rows:
        groups[(row.period_type, row.period_end)][row.concept] = row
    # Empresas que nunca reportaron deuda (ALAB, MPWR): su deuda es 0, no "sin dato".
    debt_free = not any(row.concept in DEBT_CONCEPTS for row in rows)

    derived: list[FinancialRow] = []
    for group in groups.values():
        base = next(iter(group.values()))

        def make(
            concept: str,
            value: float,
            components: list[FinancialRow],
            formula: str,
            base: FinancialRow = base,
        ) -> None:
            filed = [c.filed for c in components if c.filed is not None]
            starts = [c.period_start for c in components if c.period_start is not None]
            derived.append(
                replace(
                    base,
                    concept=concept,
                    value=value,
                    source_tag=formula,
                    derived=True,
                    filed=max(filed) if filed else None,
                    period_start=min(starts) if starts else None,
                )
            )

        g = group.get
        if "gross_profit" not in group and (rev := g("revenue")) and (cogs := g("cost_of_revenue")):
            make("gross_profit", rev.value - cogs.value, [rev, cogs], "revenue-cost_of_revenue")
        if (ebit := g("operating_income")) and (da := g("depreciation_amortization")):
            make(
                "ebitda",
                ebit.value + da.value,
                [ebit, da],
                "operating_income+depreciation_amortization",
            )
        elif (
            (pretax := g("pretax_income"))
            and (interest := g("interest_expense"))
            and (da := g("depreciation_amortization"))
        ):
            # Sin utilidad de operación (XOM y otras petroleras): EBIT = antes de impuestos +
            # intereses.
            make(
                "ebitda",
                pretax.value + interest.value + da.value,
                [pretax, interest, da],
                "pretax_income+interest_expense+depreciation_amortization",
            )
        if (cfo := g("operating_cash_flow")) and (capex := g("capex")):
            make("fcf", cfo.value - capex.value, [cfo, capex], "operating_cash_flow-capex")
        if cash := g("cash"):
            sti = g("short_term_investments")
            make(
                "cash_and_sti",
                cash.value + (sti.value if sti else 0.0),
                [cash, *([sti] if sti else [])],
                "cash+short_term_investments",
            )
        debt_parts = [r for r in (g("long_term_debt"), g("short_term_debt")) if r is not None]
        if debt_parts:
            make(
                "total_debt",
                sum(r.value for r in debt_parts),
                debt_parts,
                "long_term_debt+short_term_debt",
            )
        elif reported := g("debt_total_reported"):
            make("total_debt", reported.value, [reported], reported.source_tag or "debt_total")
        elif debt_free and (assets := g("total_assets")):
            make("total_debt", 0.0, [assets], "sin_deuda_reportada")
        if (
            "diluted_shares" not in group
            and (basic := g("basic_shares"))
            and (eps_d := g("eps_diluted"))
            and (eps_b := g("eps_basic"))
            and abs(eps_d.value - eps_b.value) <= EPS_EQUAL_TOLERANCE
        ):
            # XOM dejó de reportar acciones diluidas en 2014: su EPS diluido = básico.
            make("diluted_shares", basic.value, [basic, eps_d, eps_b], "basic_shares")
        if (
            "total_liabilities" not in group
            and (le := g("liabilities_and_equity"))
            and (eq := g("equity"))
        ):
            others = [r for r in (g("minority_interest"), g("temporary_equity")) if r is not None]
            make(
                "total_liabilities",
                le.value - eq.value - sum(r.value for r in others),
                [le, eq, *others],
                "-".join(["liabilities_and_equity", "equity", *(r.concept for r in others)]),
            )
    return derived


# --- Controles de calidad ----------------------------------------------------------------


def _quality(rows: list[FinancialRow], concepts: dict[str, ConceptSpec]) -> list[Issue]:
    issues: list[Issue] = []
    present = {r.concept for r in rows}
    for name in KEY_CONCEPTS:
        if name in concepts and name not in present:
            issues.append(
                Issue("concepto_sin_datos", {"concept": name, "tags": list(concepts[name].tags)})
            )

    balances: dict[date, dict[str, FinancialRow]] = defaultdict(dict)
    for r in rows:
        if r.period_type == "Q":
            balances[r.period_end][r.concept] = r
    unbalanced = []
    for end, b in sorted(balances.items()):
        assets, liabilities, equity = (
            b.get("total_assets"),
            b.get("total_liabilities"),
            b.get("equity"),
        )
        if not (assets and liabilities and equity) or assets.value == 0:
            continue
        rhs = liabilities.value + equity.value
        if equity.source_tag == "StockholdersEquity" and (mi := b.get("minority_interest")):
            rhs += mi.value
        if temporary := b.get("temporary_equity"):
            rhs += temporary.value
        if abs(assets.value - rhs) / abs(assets.value) > 0.01:
            unbalanced.append(end.isoformat())
    if unbalanced:
        issues.append(
            Issue(
                "balance_no_cuadra",
                {"count": len(unbalanced), "periods": unbalanced[:MAX_EXAMPLES]},
            )
        )

    negative = sorted(
        {r.period_end.isoformat() for r in rows if r.concept == "revenue" and r.value < 0}
    )
    if negative:
        issues.append(
            Issue("signo_inesperado", {"concept": "revenue", "periods": negative[:MAX_EXAMPLES]})
        )

    quarters_by_year: dict[int, set[int]] = defaultdict(set)
    for r in rows:
        if r.concept == "revenue" and r.period_type == "Q" and r.fiscal_quarter:
            quarters_by_year[r.fiscal_year].add(r.fiscal_quarter)
    if quarters_by_year:
        first_year, last_year = min(quarters_by_year), max(quarters_by_year)
        gaps = [
            f"FY{fy}Q{q}"
            for fy, qs in sorted(quarters_by_year.items())
            # El año en curso aún no termina y el primero con XBRL (2009-2011) suele venir
            # incompleto.
            if fy not in (first_year, last_year)
            for q in range(1, 5)
            if q not in qs
        ]
        if gaps:
            issues.append(
                Issue("periodo_faltante", {"concept": "revenue", "periods": gaps[:MAX_EXAMPLES]})
            )
    return issues


# --- Punto de entrada --------------------------------------------------------------------


def normalize(
    facts: CompanyFacts,
    fiscal_year_end: str | None,
    concepts: dict[str, ConceptSpec] | None = None,
    splits: Sequence[tuple[date, float]] = (),
) -> NormalizationResult:
    """Convierte `companyfacts` en filas de `financials` (Q, FY y TTM) y hechos a guardar.

    `splits`: (fecha, factor) de los splits conocidos, para dejar EPS, DPS y acciones en la
    base actual. Los hechos guardados en `xbrl_facts` quedan tal como los reportó la empresa.
    """
    concepts = concepts if concepts is not None else load_concepts()
    taxonomy = facts.facts.get(TAXONOMY, {})

    stored = [
        StoredFact(TAXONOMY, tag, spec.unit, f)
        for spec in concepts.values()
        for tag in spec.all_tags
        for f in taxonomy.get(tag, {}).get(spec.unit, [])
        if f.form in PERIODIC_FORMS
    ]
    # Un mismo tag puede aparecer en dos conceptos (ej. EarningsPerShareBasicAndDiluted).
    unique = {(s.tag, s.unit, s.fact.start, s.fact.end, s.fact.accn): s for s in stored}
    stored = list(unique.values())

    fye = FiscalYearEnd.parse(fiscal_year_end) if fiscal_year_end else infer_fiscal_year_end(facts)
    if fye is None:
        issue = Issue("sin_datos_xbrl", {"detail": "no hay 10-K/10-Q con tags us-gaap del mapa"})
        return NormalizationResult(rows=[], facts=stored, issues=[issue])

    anchors = _balance_anchors(facts)
    selected = {
        name: _select(
            spec,
            facts,
            splits,
            anchors if spec.type == "instant" else None,
            strict=name in BALANCE_IDENTITY,
        )
        for name, spec in concepts.items()
    }
    rescaled = _fix_share_scale(selected)
    ends = [end for values in selected.values() for (_, end) in values]
    cal = _Calendar(fye, ends)

    rows = [
        row for name, spec in concepts.items() for row in _period_rows(spec, selected[name], cal)
    ]
    rows += _derive(rows)
    issues = _quality(rows, concepts)
    if rescaled:
        issues.append(
            Issue(
                "escala_acciones_corregida",
                {"count": len(rescaled), "periods": rescaled[:MAX_EXAMPLES]},
            )
        )
    if cal.ambiguous:
        periods = [f"FY{fy}Q{q}" for fy, q in sorted(cal.ambiguous)]
        issues.append(Issue("fin_de_periodo_ambiguo", {"periods": periods[:MAX_EXAMPLES]}))
    rows.sort(key=lambda r: (r.period_type, r.period_end, r.concept))
    return NormalizationResult(rows=rows, facts=stored, issues=issues, fiscal_year_end=fye)
