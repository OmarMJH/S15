"""Valoración intrínseca (módulo G, PLAN.md 1.9 y 2.5).

- `GET  /valuation`: supuestos precargados, DCF con ellos, múltiplos históricos, Graham, DDM y
  los rangos del football field.
- `POST /valuation/dcf`: recalcula con los supuestos del formulario (el frontend lo llama con
  un pequeño retraso para que se sienta en vivo). Solo lee datos guardados.
- Escenarios guardados por empresa.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.companies import _benchmark_prices, _clean, _ensure_prices, _metric, _resolve, _source
from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.schemas import (
    ComparableOut,
    DcfInput,
    DcfOut,
    FcfPoint,
    GrahamOut,
    MetricOut,
    MultipleOut,
    ProjectionOut,
    RangeOut,
    ScenarioIn,
    ScenarioOut,
    SensitivityOut,
    ValuationOut,
)
from app.db.models import CompanyProfile, DcfScenario, Instrument
from app.services import company_data as cd
from app.services.compare import cached_rows
from app.services.macro import RISK_FREE_LONG
from app.services.peers import peer_symbols
from app.services.readers import (
    load_dividends,
    load_financials,
    load_macro,
    load_metrics,
    load_prices,
)
from app.services.scores import is_financial_company
from app.services.valuation import (
    Assumptions,
    ComparableRow,
    Evaluation,
    ValuationData,
    comparables,
    default_assumptions,
    evaluate,
    graham,
    load_valuation_data,
    risk_inputs,
)

router = APIRouter(prefix="/companies/{ticker}", tags=["valoración"])

TickerPath = Annotated[str, "Ticker de la acción"]


def _data(session: Session, inst: Instrument) -> ValuationData | None:
    """Datos guardados de la valoración; `None` sin precios o sin TTM."""
    prices = load_prices(session, inst.id)
    ttm = load_financials(session, inst.id, "TTM")
    if prices.empty or not ttm.periods:
        return None
    profile = session.get(CompanyProfile, inst.id)
    return load_valuation_data(
        prices=prices,
        dividends=load_dividends(session, inst.id),
        ttm=ttm,
        fy=load_financials(session, inst.id, "FY"),
        metrics_fy=load_metrics(session, inst.id, "FY"),
        financial=is_financial_company(profile.sic if profile else None),
    )


def _to_assumptions(body: DcfInput) -> Assumptions:
    return Assumptions(**body.model_dump())


def _to_input(a: Assumptions) -> DcfInput:
    return DcfInput(**a.__dict__)


def _dcf_out(data: ValuationData, ev: Evaluation) -> DcfOut:
    r = ev.result
    per_share = ev.per_share
    ranges = []
    if ev.dcf_range:
        ranges.append(RangeOut(key="dcf", label="DCF", low=ev.dcf_range[0], high=ev.dcf_range[1]))
    if ev.ddm_range:
        ranges.append(RangeOut(key="ddm", label="DDM", low=ev.ddm_range[0], high=ev.ddm_range[1]))
    return DcfOut(
        price=data.price,
        fcf_base=_clean(ev.fcf_base),
        cost_of_equity=ev.cost_of_equity,
        wacc=ev.wacc,
        equity_weight=ev.equity_weight,
        per_share=MetricOut(value=_clean(per_share), na_reason=ev.na_reason),
        upside=per_share / data.price - 1 if per_share is not None and data.price > 0 else None,
        margin_of_safety=(
            (per_share - data.price) / per_share
            if per_share is not None and per_share > 0
            else None
        ),
        enterprise_value=_clean(r.enterprise_value) if r else None,
        equity_value=_clean(r.equity_value) if r else None,
        terminal_value=_clean(r.terminal_value) if r else None,
        pv_terminal=_clean(r.pv_terminal) if r else None,
        terminal_share=_clean(r.terminal_share) if r else None,
        projection=[
            ProjectionOut(
                year=p.year,
                growth=p.growth,
                fcf=p.fcf,
                discount_factor=p.discount_factor,
                present_value=p.present_value,
            )
            for p in (r.projection if r else [])
        ],
        sensitivity=SensitivityOut(
            waccs=ev.waccs,
            growths=ev.growths,
            values=[[_clean(v) for v in row] for row in ev.grid],
        ),
        implied_growth=_metric(ev.implied_growth),
        ddm=_metric(ev.ddm),
        ranges=ranges,
    )


def _fixed_ranges(
    data: ValuationData, graham_value: float | None, comps: list[ComparableRow]
) -> list[RangeOut]:
    """Rangos que no dependen de los supuestos: múltiplos históricos y de pares (p25–p75),
    Graham y 52 semanas."""
    out: list[RangeOut] = []
    for m in data.multiples:
        lo, hi = m.implied_p25, m.implied_p75
        if lo is not None and hi is not None and hi > 0:
            out.append(RangeOut(key=m.key, label=f"{m.label} histórico", low=max(lo, 0.0), high=hi))
    for c in comps:
        lo, hi = c.implied_p25, c.implied_p75
        if lo is not None and hi is not None and hi > 0:
            out.append(
                RangeOut(
                    key=f"peers_{c.key}", label=f"{c.label} de pares", low=max(lo, 0.0), high=hi
                )
            )
    if graham_value is not None:
        out.append(RangeOut(key="graham", label="Graham", low=graham_value, high=graham_value))
    low, high = data.range_52w
    if low is not None and high is not None:
        out.append(RangeOut(key="range_52w", label="Rango 52 semanas", low=low, high=high))
    return out


def _risk_free(session: Session) -> tuple[float | None, date | None]:
    series = load_macro(session, RISK_FREE_LONG)
    if series.empty:
        return None, None
    return float(series.iloc[-1]) / 100.0, series.index[-1].date()


@router.get("/valuation", response_model=ValuationOut, summary="Valoración intrínseca (módulo G)")
def valuation(
    ticker: TickerPath, session: SessionDep, providers: ProvidersDep, now: NowDep
) -> ValuationOut:
    inst = _resolve(session, providers, ticker, now)
    warnings = _ensure_prices(session, providers, inst, now)
    status_ = cd.ensure_fundamentals(session, providers, inst, now)
    warnings += status_.warnings
    warnings += cd.ensure_risk_free(session, providers, now, RISK_FREE_LONG)
    bench = _benchmark_prices(session, providers, cd.BENCHMARK, now, warnings)
    sources = [
        _source(session, inst.id, "prices"),
        _source(session, inst.id, "fundamentals"),
        _source(session, None, f"macro:{RISK_FREE_LONG}"),
    ]
    profile = session.get(CompanyProfile, inst.id)
    financial = is_financial_company(profile.sic if profile else None)
    data = _data(session, inst) if status_.available else None
    if data is None:
        return ValuationOut(
            ticker=inst.symbol,
            available=False,
            note=status_.note or "Sin estados financieros TTM",
            financial_company=financial,
            price=None,
            price_date=None,
            period_end=None,
            shares=None,
            net_debt=None,
            total_debt=None,
            market_cap=None,
            fcf_ttm=None,
            fcf_avg3=None,
            defaults=None,
            notes={},
            dcf=None,
            multiples=[],
            comparables=[],
            comparables_peers=[],
            comparables_note=None,
            graham=None,
            ranges=[],
            fcf_history=[],
            sources=sources,
            warnings=warnings,
        )

    rf, rf_date = _risk_free(session)
    defaults, notes = default_assumptions(
        data,
        risk_free=rf,
        risk_free_date=rf_date,
        beta=risk_inputs(load_prices(session, inst.id), bench),
    )
    g = graham(data)
    peers = peer_symbols(session, inst)
    cached, _ = cached_rows(session, peers, now)
    used = [p for p in peers if p in cached]
    comps = comparables(data, [cached[p].values for p in used])
    if not peers:
        comps_note: str | None = "Sin pares: revisa la pestaña Pares"
    elif not any(c.median is not None for c in comps):
        comps_note = (
            f"Faltan datos de los pares ({len(used)} de {len(peers)} cargados; se necesitan 3 "
            "con múltiplo positivo): ábrelos en la pestaña Pares"
        )
    else:
        comps_note = None
    return ValuationOut(
        ticker=inst.symbol,
        available=True,
        note=None,
        financial_company=data.financial,
        price=data.price,
        price_date=data.price_date,
        period_end=data.period_end,
        shares=_clean(data.shares),
        net_debt=_clean(data.net_debt),
        total_debt=_clean(data.total_debt),
        market_cap=_clean(data.market_cap),
        fcf_ttm=_clean(data.fcf_ttm),
        fcf_avg3=_clean(data.fcf_avg3),
        defaults=_to_input(defaults),
        notes=notes,
        dcf=_dcf_out(data, evaluate(data, defaults)),
        multiples=[
            MultipleOut(
                key=m.key,
                label=m.label,
                current=_clean(m.current),
                mean_5y=_clean(m.stats_5y.mean),
                median_5y=_clean(m.stats_5y.median),
                mean_10y=_clean(m.stats_10y.mean),
                median_10y=_clean(m.stats_10y.median),
                points_10y=m.stats_10y.count,
                implied_price=_clean(m.implied_median),
            )
            for m in data.multiples
        ],
        comparables=[
            ComparableOut(
                key=c.key,
                label=c.label,
                current=_clean(c.current),
                peers=c.peers,
                median=_clean(c.median),
                p25=_clean(c.p25),
                p75=_clean(c.p75),
                implied_price=_clean(c.implied_median),
                implied_low=_clean(c.implied_p25),
                implied_high=_clean(c.implied_p75),
            )
            for c in comps
        ],
        comparables_peers=used,
        comparables_note=comps_note,
        graham=GrahamOut(value=_metric(g), eps=_clean(data.eps), bvps=_clean(data.bvps)),
        ranges=_fixed_ranges(data, g.value, comps),
        fcf_history=[
            FcfPoint(fiscal_year=fy, period_end=end, value=_clean(v))
            for fy, end, v in data.fcf_history[-10:]
        ],
        sources=sources,
        warnings=warnings,
    )


def _stored_instrument(session: Session, ticker: str) -> Instrument:
    try:
        symbol = cd.normalize_symbol(ticker)
    except cd.InvalidSymbol as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    inst = cd.get_instrument(session, symbol)
    if inst is None:
        raise HTTPException(status_code=404, detail=f"Sin datos de {symbol}: abre su ficha primero")
    return inst


def _stored_data(session: Session, inst: Instrument) -> ValuationData:
    data = _data(session, inst)
    if data is None:
        raise HTTPException(
            status_code=409, detail=f"{inst.symbol} no tiene precios o estados financieros TTM"
        )
    return data


@router.post("/valuation/dcf", response_model=DcfOut, summary="Recalcula el DCF con supuestos")
def recalculate(ticker: TickerPath, body: DcfInput, session: SessionDep) -> DcfOut:
    inst = _stored_instrument(session, ticker)
    data = _stored_data(session, inst)
    return _dcf_out(data, evaluate(data, _to_assumptions(body)))


# --- Escenarios --------------------------------------------------------------------------


def _scenario_out(s: DcfScenario) -> ScenarioOut:
    return ScenarioOut(
        id=s.id,
        name=s.name,
        assumptions=DcfInput.model_validate(s.assumptions),
        created_at=s.created_at,
        price=float(s.result["price"]),
        per_share=s.result.get("per_share"),
        upside=s.result.get("upside"),
    )


@router.get(
    "/valuation/scenarios", response_model=list[ScenarioOut], summary="Escenarios guardados"
)
def list_scenarios(ticker: TickerPath, session: SessionDep) -> list[ScenarioOut]:
    inst = _stored_instrument(session, ticker)
    rows = session.scalars(
        select(DcfScenario)
        .where(DcfScenario.instrument_id == inst.id)
        .order_by(DcfScenario.created_at.desc(), DcfScenario.id.desc())
    )
    return [_scenario_out(s) for s in rows]


@router.post(
    "/valuation/scenarios",
    response_model=ScenarioOut,
    status_code=status.HTTP_201_CREATED,
    summary="Guarda los supuestos y el resultado actual",
)
def create_scenario(ticker: TickerPath, body: ScenarioIn, session: SessionDep) -> ScenarioOut:
    inst = _stored_instrument(session, ticker)
    data = _stored_data(session, inst)
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(status_code=422, detail="El escenario necesita un nombre")
    exists = session.scalar(
        select(DcfScenario.id).where(DcfScenario.instrument_id == inst.id, DcfScenario.name == name)
    )
    if exists is not None:
        raise HTTPException(status_code=409, detail=f"Ya existe el escenario «{name}»")
    out = _dcf_out(data, evaluate(data, _to_assumptions(body.assumptions)))
    scenario = DcfScenario(
        instrument_id=inst.id,
        name=name,
        assumptions=body.assumptions.model_dump(mode="json"),
        result={"price": out.price, "per_share": out.per_share.value, "upside": out.upside},
    )
    session.add(scenario)
    session.commit()
    return _scenario_out(scenario)


@router.delete(
    "/valuation/scenarios/{scenario_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borra un escenario",
)
def delete_scenario(ticker: TickerPath, scenario_id: int, session: SessionDep) -> None:
    inst = _stored_instrument(session, ticker)
    scenario = session.get(DcfScenario, scenario_id)
    if scenario is None or scenario.instrument_id != inst.id:
        raise HTTPException(status_code=404, detail=f"No existe el escenario {scenario_id}")
    session.delete(scenario)
    session.commit()
