"""Analistas, eventos, insiders, propiedad y noticias (PLAN.md 1.12, 1.13 y 3.7; entrega 2.6).

| Dataset     | Proveedor | Qué guarda                                                     |
|-------------|-----------|----------------------------------------------------------------|
| `analysts`  | Finnhub   | recomendaciones mensuales y sorpresas de EPS                    |
| `calendar`  | Finnhub   | fechas de reporte (pasadas y próximas) con su consenso          |
| `insiders`  | Finnhub   | Formularios 4                                                   |
| `news`      | Finnhub   | noticias de los últimos 30 días (se conservan 90)               |
| `estimates` | yfinance  | precio objetivo, estimados, short interest y fechas de dividendo|
| `ownership` | yfinance  | institucionales, % de insiders e instituciones y cargos        |

Frescura (PLAN.md 3.7): 24 h bajo demanda (noticias 6 h; propiedad 7 días). El job diario usa
20 h para que un horario un poco antes del de ayer no se salte la carga.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import (
    AnalystRecommendation,
    CalendarEvent,
    Earnings,
    Estimate,
    InsiderRoster,
    InsiderTransaction,
    InstitutionalHolding,
    Instrument,
    News,
    OwnershipSummary,
    PriceTarget,
    ShortInterest,
)
from app.db.upsert import upsert
from app.providers.registry import AnalystProvider, EstimatesProvider, Providers
from app.providers.schemas import (
    EarningsEventIn,
    EarningsSurpriseIn,
    EstimateIn,
    InsiderTransactionIn,
    NewsIn,
    OwnershipIn,
    QuoteInfoIn,
    RecommendationIn,
)
from app.services.refresh import Outcome, run_dataset

ANALYSTS = "analysts"
CALENDAR = "calendar"
INSIDERS = "insiders"
NEWS = "news"
ESTIMATES = "estimates"
OWNERSHIP = "ownership"

CALENDAR_PAST = timedelta(days=35)
CALENDAR_AHEAD = timedelta(days=120)
INSIDER_HISTORY = timedelta(days=730)
NEWS_WINDOW = timedelta(days=30)
OVERLAP = timedelta(days=30)  # se vuelve a pedir un poco hacia atrás (filings tardíos)


@dataclass(frozen=True)
class Ages:
    analysts: timedelta
    calendar: timedelta
    insiders: timedelta
    news: timedelta
    estimates: timedelta
    ownership: timedelta


ON_DEMAND = Ages(
    analysts=timedelta(hours=24),
    calendar=timedelta(hours=24),
    insiders=timedelta(hours=24),
    news=timedelta(hours=6),
    estimates=timedelta(hours=24),
    ownership=timedelta(days=7),
)
WATCHLIST = Ages(
    analysts=timedelta(hours=20),
    calendar=timedelta(hours=20),
    insiders=timedelta(hours=20),
    news=timedelta(hours=20),
    estimates=timedelta(hours=20),
    ownership=timedelta(days=7),
)


# --- Analistas (Finnhub) -----------------------------------------------------------------


def refresh_analysts(
    session: Session, providers: Providers, inst: Instrument, now: datetime, max_age: timedelta
) -> Outcome:
    def fetch_both(
        p: AnalystProvider,
    ) -> tuple[list[RecommendationIn], list[EarningsSurpriseIn]]:
        return (
            p.get_recommendations(inst.symbol, instrument_id=inst.id),
            p.get_earnings_surprises(inst.symbol, instrument_id=inst.id),
        )

    def store(
        value: tuple[list[RecommendationIn], list[EarningsSurpriseIn]], provider: str
    ) -> None:
        recs, surprises = value
        upsert(
            session,
            AnalystRecommendation,
            [{"instrument_id": inst.id, **r.model_dump(), "source": provider} for r in recs],
        )
        upsert(
            session,
            Earnings,
            [{"instrument_id": inst.id, **s.model_dump(), "source": provider} for s in surprises],
            # La fecha de reporte la pone el calendario: no se borra.
            update_columns=[
                "fiscal_year",
                "fiscal_quarter",
                "eps_actual",
                "eps_estimate",
                "surprise_pct",
                "source",
            ],
        )
        link_report_dates(session, inst)

    return run_dataset(
        session,
        inst,
        ANALYSTS,
        now,
        max_age,
        label="Analistas",
        fetch=lambda: providers.analysts.run(fetch_both),
        store=store,
    )


# --- Calendario de reportes (Finnhub) ----------------------------------------------------


def link_report_dates(session: Session, inst: Instrument) -> None:
    """Pone la fecha de reporte a cada sorpresa con el evento del calendario del mismo
    trimestre fiscal. Se llama desde los dos lados: llegan en datasets distintos."""
    reported: dict[tuple[int, int], date] = {}
    for event in session.scalars(
        select(CalendarEvent).where(
            CalendarEvent.instrument_id == inst.id, CalendarEvent.type == "earnings"
        )
    ):
        d = event.details or {}
        if d.get("eps_actual") is not None and d.get("fiscal_year") and d.get("fiscal_quarter"):
            reported[(int(d["fiscal_year"]), int(d["fiscal_quarter"]))] = event.date
    for (year, quarter), day in reported.items():
        session.execute(
            update(Earnings)
            .where(
                Earnings.instrument_id == inst.id,
                Earnings.fiscal_year == year,
                Earnings.fiscal_quarter == quarter,
            )
            .values(report_date=day)
        )


def refresh_calendar(
    session: Session, providers: Providers, inst: Instrument, now: datetime, max_age: timedelta
) -> Outcome:
    start, end = now.date() - CALENDAR_PAST, now.date() + CALENDAR_AHEAD

    def store(events: list[EarningsEventIn], provider: str) -> None:
        # Una fecha que se movió no debe quedar duplicada: se reemplaza la ventana consultada.
        session.execute(
            delete(CalendarEvent).where(
                CalendarEvent.instrument_id == inst.id,
                CalendarEvent.type == "earnings",
                CalendarEvent.date >= start,
                CalendarEvent.date <= end,
            )
        )
        upsert(
            session,
            CalendarEvent,
            [
                {
                    "instrument_id": inst.id,
                    "date": e.date,
                    "type": "earnings",
                    "details": e.model_dump(mode="json", exclude={"date"}),
                    "source": provider,
                }
                for e in {e.date: e for e in events}.values()
            ],
        )
        link_report_dates(session, inst)

    return run_dataset(
        session,
        inst,
        CALENDAR,
        now,
        max_age,
        label="Calendario",
        fetch=lambda: providers.events.run(
            lambda p: p.get_earnings_calendar(inst.symbol, start, end, instrument_id=inst.id)
        ),
        store=store,
    )


# --- Insiders (Finnhub) ------------------------------------------------------------------


def refresh_insiders(
    session: Session, providers: Providers, inst: Instrument, now: datetime, max_age: timedelta
) -> Outcome:
    last = session.scalar(
        select(func.max(InsiderTransaction.filing_date)).where(
            InsiderTransaction.instrument_id == inst.id
        )
    )
    since = last - OVERLAP if last else now.date() - INSIDER_HISTORY

    def store(rows: list[InsiderTransactionIn], provider: str) -> None:
        # Un Formulario 4 puede repetir líneas idénticas: una por llave.
        unique = {r.id[:255]: r for r in rows}
        upsert(
            session,
            InsiderTransaction,
            [
                {
                    "instrument_id": inst.id,
                    "provider_id": r.id[:255],
                    "filing_date": r.filing_date,
                    "transaction_date": r.transaction_date,
                    "name": r.name[:255],
                    "code": r.code[:8],
                    "shares": r.shares,
                    "price": r.price,
                    "value": abs(r.shares) * r.price if r.price else None,
                    "shares_after": r.shares_after,
                    "derivative": r.derivative,
                    "source": provider,
                }
                for r in unique.values()
            ],
        )

    return run_dataset(
        session,
        inst,
        INSIDERS,
        now,
        max_age,
        label="Insiders",
        fetch=lambda: providers.insiders.run(
            lambda p: p.get_insider_transactions(inst.symbol, since, instrument_id=inst.id)
        ),
        store=store,
    )


# --- Noticias (Finnhub) ------------------------------------------------------------------


def refresh_news(
    session: Session, providers: Providers, inst: Instrument, now: datetime, max_age: timedelta
) -> Outcome:
    last = session.scalar(select(func.max(News.published_at)).where(News.instrument_id == inst.id))
    floor = now.date() - NEWS_WINDOW
    start = max(last.date() - timedelta(days=2), floor) if last else floor

    def store(items: list[NewsIn], provider: str) -> None:
        if not items:
            return
        stmt = insert(News).values(
            [
                {
                    "instrument_id": inst.id,
                    "url": n.url,
                    "published_at": n.published_at,
                    "headline": n.headline,
                    "summary": n.summary,
                    "publisher": (n.publisher or "")[:255] or None,
                    "source": provider,
                }
                for n in {n.url: n for n in items}.values()
            ]
        )
        session.execute(stmt.on_conflict_do_nothing())

    return run_dataset(
        session,
        inst,
        NEWS,
        now,
        max_age,
        label="Noticias",
        fetch=lambda: providers.news.run(
            lambda p: p.get_company_news(inst.symbol, start, now.date(), instrument_id=inst.id)
        ),
        store=store,
    )


# --- Precio objetivo, estimados, short interest y dividendos (yfinance) ------------------


def refresh_estimates(
    session: Session, providers: Providers, inst: Instrument, now: datetime, max_age: timedelta
) -> Outcome:
    today = now.date()

    def fetch_both(p: EstimatesProvider) -> tuple[QuoteInfoIn, list[EstimateIn]]:
        return (
            p.get_quote_info(inst.symbol, instrument_id=inst.id),
            p.get_estimates(inst.symbol, instrument_id=inst.id),
        )

    def store(value: tuple[QuoteInfoIn, list[EstimateIn]], provider: str) -> None:
        info, estimates = value
        if info.price_target is not None:
            upsert(
                session,
                PriceTarget,
                [
                    {
                        "instrument_id": inst.id,
                        "as_of": today,
                        **info.price_target.model_dump(),
                        "source": provider,
                    }
                ],
            )
        for i, s in enumerate(info.short_interest):
            row = {"instrument_id": inst.id, **s.model_dump(), "source": provider}
            if i == 0:
                upsert(session, ShortInterest, [row])
            else:  # el del mes anterior no trae % ni días: no pisa uno completo
                session.execute(insert(ShortInterest).values(row).on_conflict_do_nothing())
        for kind, day in (
            ("ex_dividend", info.ex_dividend),
            ("dividend_payment", info.dividend_payment),
        ):
            if day is not None:
                upsert(
                    session,
                    CalendarEvent,
                    [
                        {
                            "instrument_id": inst.id,
                            "date": day,
                            "type": kind,
                            "details": {"amount": info.last_dividend},
                            "source": provider,
                        }
                    ],
                )
        upsert(
            session,
            Estimate,
            [
                {"instrument_id": inst.id, "as_of": today, **e.model_dump(), "source": provider}
                for e in estimates
            ],
        )

    return run_dataset(
        session,
        inst,
        ESTIMATES,
        now,
        max_age,
        label="Estimados y precio objetivo",
        fetch=lambda: providers.estimates.run(fetch_both),
        store=store,
    )


# --- Institucionales y cargos de insiders (yfinance) -------------------------------------


def refresh_ownership(
    session: Session, providers: Providers, inst: Instrument, now: datetime, max_age: timedelta
) -> Outcome:
    def store(own: OwnershipIn, provider: str) -> None:
        if any(
            v is not None for v in (own.insiders_pct, own.institutions_pct, own.institutions_count)
        ):
            upsert(
                session,
                OwnershipSummary,
                [
                    {
                        "instrument_id": inst.id,
                        "as_of": now.date(),
                        "insiders_pct": own.insiders_pct,
                        "institutions_pct": own.institutions_pct,
                        "institutions_float_pct": own.institutions_float_pct,
                        "institutions_count": own.institutions_count,
                        "source": provider,
                    }
                ],
            )
        upsert(
            session,
            InstitutionalHolding,
            [
                {
                    "instrument_id": inst.id,
                    "report_date": h.report_date,
                    "holder": h.holder[:255],
                    "shares": h.shares,
                    "value": h.value,
                    "pct_outstanding": h.pct_held,
                    "change": h.pct_change,
                    "source": provider,
                }
                for h in {(h.report_date, h.holder[:255]): h for h in own.holders}.values()
            ],
        )
        if own.roster:
            session.execute(delete(InsiderRoster).where(InsiderRoster.instrument_id == inst.id))
            upsert(
                session,
                InsiderRoster,
                [
                    {
                        "instrument_id": inst.id,
                        "name": r.name.upper()[:255],
                        "position": r.position,
                        "shares": r.shares,
                        "source": provider,
                    }
                    for r in {r.name.upper(): r for r in own.roster}.values()
                ],
            )

    return run_dataset(
        session,
        inst,
        OWNERSHIP,
        now,
        max_age,
        label="Institucionales",
        fetch=lambda: providers.ownership.run(
            lambda p: p.get_ownership(inst.symbol, instrument_id=inst.id)
        ),
        store=store,
    )


REFRESHERS = {
    ANALYSTS: refresh_analysts,
    CALENDAR: refresh_calendar,
    INSIDERS: refresh_insiders,
    NEWS: refresh_news,
    ESTIMATES: refresh_estimates,
    OWNERSHIP: refresh_ownership,
}


def refresh(
    session: Session,
    providers: Providers,
    inst: Instrument,
    now: datetime,
    datasets: tuple[str, ...] = tuple(REFRESHERS),
    ages: Ages = ON_DEMAND,
) -> dict[str, Outcome]:
    """Refresca los datasets pedidos (solo acciones: los ETF no tienen analistas ni insiders)."""
    if inst.type == "etf":
        return {d: Outcome("skipped") for d in datasets}
    return {d: REFRESHERS[d](session, providers, inst, now, getattr(ages, d)) for d in datasets}


def warnings(outcomes: dict[str, Outcome]) -> list[str]:
    """Avisos para la ficha: fallas y falta de configuración (la pestaña quedaría vacía)."""
    return [o.warning for o in outcomes.values() if o.warning]


def as_date(value: datetime | date) -> date:
    return value.date() if isinstance(value, datetime) else value
