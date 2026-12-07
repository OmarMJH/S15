"""Estado de los jobs del worker, botón "Actualizar ahora" (PLAN.md 2.3) e intervalo de las
cotizaciones de la lista."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.api.deps import NowDep, SessionDep
from app.api.schemas import (
    JobRunOut,
    JobScheduleOut,
    JobsOut,
    QuoteSettingsIn,
    QuoteSettingsOut,
    RefreshRequestOut,
)
from app.core.market_calendar import current_session
from app.db.models import JobRequest, JobRun
from app.services import app_settings
from app.worker.jobs import INTRADAY_QUOTES, JOBS
from app.worker.runner import REFRESH_JOB
from app.worker.schedule import DuringSession

router = APIRouter(prefix="/jobs", tags=["jobs"])

_LABELS = {job.name: job.label or job.name for job in JOBS}


def _run(run: JobRun) -> JobRunOut:
    return JobRunOut(
        job=run.job,
        label=_LABELS.get(run.job, run.job),
        scheduled_for=run.scheduled_for,
        started_at=run.started_at,
        finished_at=run.finished_at,
        status=run.status,
        stats={k: int(v) for k, v in run.stats.items() if isinstance(v, int | float)},
        error=run.error,
    )


def _request(session: Session, req: JobRequest) -> RefreshRequestOut:
    runs = session.scalars(
        select(JobRun).where(JobRun.request_id == req.id).order_by(JobRun.started_at)
    ).all()
    state = "done" if req.done_at else "running" if req.picked_at else "queued"
    return RefreshRequestOut(
        id=req.id,
        requested_at=req.requested_at,
        picked_at=req.picked_at,
        done_at=req.done_at,
        state=state,
        runs=[_run(r) for r in runs],
    )


def _latest_request(session: Session) -> JobRequest | None:
    return session.scalars(
        select(JobRequest)
        .where(JobRequest.job == REFRESH_JOB)
        .order_by(JobRequest.requested_at.desc(), JobRequest.id.desc())
        .limit(1)
    ).one_or_none()


@router.get("", response_model=JobsOut, summary="Horarios, última ejecución y última solicitud")
def jobs_status(session: SessionDep) -> JobsOut:
    latest_runs: dict[str, JobRun] = {}
    for run in session.scalars(
        select(JobRun).ext(distinct_on(JobRun.job)).order_by(JobRun.job, JobRun.started_at.desc())
    ):
        latest_runs[run.job] = run
    req = _latest_request(session)
    return JobsOut(
        request=_request(session, req) if req else None,
        jobs=[
            JobScheduleOut(
                job=job.name,
                label=job.label or job.name,
                schedule=job.schedule_for(session).describe(),
                manual=job.manual,
                last_run=_run(latest_runs[job.name]) if job.name in latest_runs else None,
            )
            for job in JOBS
        ],
    )


@router.post(
    "/refresh",
    response_model=RefreshRequestOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Actualizar ahora: el worker la toma en menos de un minuto",
    responses={200: {"description": "Ya había una solicitud en cola o en curso"}},
)
def request_refresh(session: SessionDep, response: Response, now: NowDep) -> RefreshRequestOut:
    req = _latest_request(session)
    if req is not None and req.done_at is None:
        response.status_code = status.HTTP_200_OK
        return _request(session, req)
    req = JobRequest(job=REFRESH_JOB, params={}, requested_at=now)
    session.add(req)
    session.commit()
    return _request(session, req)


def _quote_settings(session: Session, now: datetime) -> QuoteSettingsOut:
    schedule = INTRADAY_QUOTES.schedule_for(session)
    market = current_session(now)
    upcoming = schedule.next_slot(now) if isinstance(schedule, DuringSession) else None
    return QuoteSettingsOut(
        interval_minutes=app_settings.quote_interval(session),
        options=list(app_settings.QUOTE_INTERVALS),
        default_minutes=app_settings.DEFAULT_QUOTE_INTERVAL,
        market_open=market.open <= now < market.close,
        next_slot=upcoming.astimezone(UTC) if upcoming else None,
    )


@router.get(
    "/quotes",
    response_model=QuoteSettingsOut,
    summary="Cada cuánto se cotiza la lista con el mercado abierto",
)
def quote_settings(session: SessionDep, now: NowDep) -> QuoteSettingsOut:
    return _quote_settings(session, now)


@router.put(
    "/quotes",
    response_model=QuoteSettingsOut,
    summary="Cambia el intervalo; el worker lo aplica en su siguiente ciclo (< 1 min)",
)
def update_quote_settings(
    body: QuoteSettingsIn, session: SessionDep, now: NowDep
) -> QuoteSettingsOut:
    try:
        app_settings.set_quote_interval(session, body.interval_minutes)
    except app_settings.InvalidSetting as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _quote_settings(session, now)
