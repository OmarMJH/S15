"""Vista Estado de datos (PLAN.md 2.11): proveedores, frescura y problemas de calidad."""

from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import case, func, select

from app.api.deps import NowDep, SessionDep, SettingsDep
from app.api.schemas import DatasetStatus, DataStatusOut, IssueOut, ProviderStatus
from app.db.models import ApiCall, DataFreshness, DataIssue, Instrument

router = APIRouter(tags=["estado de datos"])

# (nombre, límite publicado, ¿tiene adaptador?)
PROVIDERS = [
    ("yfinance", "sin límite publicado (1 petición cada ~1.5 s)", True),
    ("sec_edgar", "10/s (se usan 5/s)", True),
    ("fred", "120/min (se usa 1/s)", True),
    ("finnhub", "60/min (se usan ~48/min)", True),
    ("alpaca", "200/min", False),
    ("tiingo", "50/hora, 1 000/día", False),
]


@router.get("/data-status", response_model=DataStatusOut, summary="Estado de proveedores y datos")
def data_status(session: SessionDep, settings: SettingsDep, now: NowDep) -> DataStatusOut:
    since = now - timedelta(hours=24)
    usage = {
        provider: (calls, errors, last)
        for provider, calls, errors, last in session.execute(
            select(
                ApiCall.provider,
                func.count(),
                func.sum(case((ApiCall.error.is_not(None), 1), else_=0)),
                func.max(ApiCall.ts),
            )
            .where(ApiCall.ts >= since)
            .group_by(ApiCall.provider)
        )
    }
    configured = {
        "yfinance": (True, None),
        "sec_edgar": (
            bool(settings.sec_user_agent),
            None if settings.sec_user_agent else "falta SEC_USER_AGENT",
        ),
        "fred": (
            bool(settings.fred_api_key),
            None if settings.fred_api_key else "falta FRED_API_KEY",
        ),
        "finnhub": (
            bool(settings.finnhub_api_key),
            None if settings.finnhub_api_key else "falta FINNHUB_API_KEY",
        ),
    }
    providers = []
    for name, limit, implemented in PROVIDERS:
        ok, note = configured.get(name, (False, None))
        if not implemented:
            note = "adaptador pendiente (respaldo de precios)"
        calls, errors, last = usage.get(name, (0, 0, None))
        providers.append(
            ProviderStatus(
                name=name,
                configured=ok and implemented,
                note=note,
                limit=limit,
                calls_24h=int(calls or 0),
                errors_24h=int(errors or 0),
                last_call_at=last,
            )
        )

    datasets = [
        DatasetStatus(
            ticker=symbol,
            dataset=f.dataset,
            last_success_at=f.last_success_at,
            last_attempt_at=f.last_attempt_at,
            last_error=f.last_error,
            source=f.source,
        )
        for f, symbol in session.execute(
            select(DataFreshness, Instrument.symbol)
            .outerjoin(Instrument, Instrument.id == DataFreshness.instrument_id)
            .order_by(DataFreshness.last_attempt_at.desc().nulls_last())
            .limit(200)
        )
    ]
    issues = [
        IssueOut(
            id=i.id,
            ticker=symbol,
            dataset=i.dataset,
            check=i.check,
            details=i.details,
            detected_at=i.detected_at,
        )
        for i, symbol in session.execute(
            select(DataIssue, Instrument.symbol)
            .outerjoin(Instrument, Instrument.id == DataIssue.instrument_id)
            .where(DataIssue.resolved.is_(False))
            .order_by(DataIssue.detected_at.desc())
            .limit(100)
        )
    ]
    return DataStatusOut(providers=providers, datasets=datasets, issues=issues)
