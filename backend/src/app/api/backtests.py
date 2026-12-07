"""Backtesting: corre una estrategia y devuelve curvas, métricas y operaciones (PLAN.md 3.3).

Los resultados no se guardan: cada corrida se calcula con los datos de ese momento.
"""

from typing import Annotated

from fastapi import APIRouter, Body, HTTPException

from app.api.deps import NowDep, ProvidersDep, SessionDep
from app.api.schemas import (
    BacktestIn,
    BacktestLineOut,
    BacktestOut,
    BacktestPickOut,
    BacktestRebalanceOut,
    BacktestStatsOut,
    BacktestTradeOut,
    ScreenDefinition,
    SmaBacktestIn,
)
from app.api.screener import definition_errors
from app.services import backtest as svc
from app.services import company_data as cd

router = APIRouter(prefix="/backtests", tags=["backtesting"])


def _out(result: svc.BacktestResult) -> BacktestOut:
    dates = [ts.date() for ts in result.lines[0].equity.index]
    lines = []
    for line in result.lines:
        perf = line.performance
        dd = perf.max_drawdown
        lines.append(
            BacktestLineOut(
                key=line.key,
                label=line.label,
                values=[round(float(v), 4) for v in line.equity.to_numpy()],
                final_value=perf.final_value,
                total_return=perf.total_return,
                cagr=perf.cagr,
                volatility=perf.volatility,
                sharpe=perf.sharpe,
                max_drawdown=dd.value if dd else None,
                max_drawdown_peak=dd.peak if dd else None,
                max_drawdown_trough=dd.trough if dd else None,
            )
        )
    stats = result.stats
    return BacktestOut(
        kind=result.kind,
        title=result.title,
        start=result.start,
        end=result.end,
        capital=result.capital,
        cost_pct=result.cost * 100,
        dates=dates,
        lines=lines,
        drawdown=[round(float(v), 6) for v in result.drawdown.to_numpy()],
        stats=BacktestStatsOut(
            trades=stats.trades,
            closed=stats.closed,
            win_rate=stats.win_rate,
            average=stats.average,
            best=stats.best,
            worst=stats.worst,
            exposure=stats.exposure,
            average_invested=stats.average_invested,
            costs=result.costs,
        ),
        trades=[
            BacktestTradeOut(
                ticker=t.ticker,
                entry_date=t.entry_date,
                entry_price=t.entry_price,
                exit_date=t.exit_date,
                exit_price=t.exit_price,
                return_=t.return_,
                sessions=t.sessions,
            )
            for t in result.trades
        ],
        rebalances=[
            BacktestRebalanceOut(
                signal=r.signal,
                executed=r.executed,
                evaluated=r.evaluated,
                passed=r.passed,
                picks=[
                    BacktestPickOut(ticker=p.ticker, value=p.value, filed=p.filed) for p in r.picks
                ],
            )
            for r in result.rebalances
        ],
        warnings=result.warnings,
        pit_computed=result.pit_computed,
    )


@router.post(
    "",
    response_model=BacktestOut,
    summary="Corre un backtest: cruce de medias de un ticker o screener con rebalanceo",
)
def run_backtest(
    body: Annotated[BacktestIn, Body()],
    session: SessionDep,
    providers: ProvidersDep,
    now: NowDep,
) -> BacktestOut:
    common = svc.Common(
        start=body.start, end=body.end, capital=body.capital, cost=body.cost_pct / 100
    )
    try:
        if isinstance(body, SmaBacktestIn):
            request = svc.SmaRequest(common, cd.normalize_symbol(body.ticker), body.fast, body.slow)
            result = svc.run_sma(session, providers, request, now)
        else:
            errors = definition_errors(ScreenDefinition(filters=body.filters, sort=body.sort))
            if errors:
                raise HTTPException(status_code=422, detail="; ".join(errors))
            screen = svc.ScreenRequest(
                common=common,
                universe=body.universe,
                tickers=tuple(cd.normalize_symbol(t) for t in body.tickers),
                filters=[f.model_dump() for f in body.filters],
                sort_field=body.sort.field if body.sort else None,
                sort_desc=body.sort.desc if body.sort else False,
                max_positions=body.max_positions,
                frequency=body.frequency,
                label=body.label,
            )
            result = svc.run_screen(session, providers, screen, now)
    except (cd.InvalidSymbol, svc.InvalidBacktest) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except cd.NoData as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    session.commit()
    return _out(result)
