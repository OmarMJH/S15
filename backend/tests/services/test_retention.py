"""Limpieza semanal: se conserva el último lote de cada grupo y todo lo de 30 días."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    ApiCall,
    Instrument,
    IntradayBar,
    IntradayQuote,
    JobRequest,
    MetricsSnapshot,
    News,
    RawResponse,
)
from app.db.upsert import upsert
from app.services.retention import cleanup

pytestmark = pytest.mark.db

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


def _raw(
    session: Session, provider: str, endpoint: str, inst: int | None, days: float, **params: object
) -> RawResponse:
    row = RawResponse(
        provider=provider,
        endpoint=endpoint,
        params=params,
        instrument_id=inst,
        fetched_at=NOW - timedelta(days=days),
        status=200,
        payload=b"x",
    )
    session.add(row)
    return row


def test_limpieza(db_session: Session) -> None:
    upsert(db_session, Instrument, [{"symbol": "AAA", "type": "stock"}, {"symbol": "BBB"}])
    a, b = db_session.scalars(select(Instrument.id).order_by(Instrument.symbol)).all()
    # companyfacts de AAA: el último lote son dos respuestas (CIK actual y anterior).
    old = _raw(db_session, "sec_edgar", "companyfacts", a, 60)
    batch = [
        _raw(db_session, "sec_edgar", "companyfacts", a, 40),
        _raw(db_session, "sec_edgar", "companyfacts", a, 40 - 0.01),
    ]
    other = _raw(db_session, "sec_edgar", "companyfacts", b, 90)  # el único de BBB
    # Historial de precios: `start` cambia cada día pero no distingue grupos.
    stale = _raw(db_session, "yfinance", "history", a, 50, symbol="AAA", start="2026-09-01")
    recent = _raw(db_session, "yfinance", "history", a, 10, symbol="AAA", start="2026-11-01")
    fred = _raw(db_session, "fred", "series/observations", None, 100, series_id="DTB3")
    db_session.add_all(
        [
            ApiCall(provider="sec_edgar", endpoint="x", ts=NOW - timedelta(days=100)),
            ApiCall(provider="sec_edgar", endpoint="x", ts=NOW - timedelta(days=10)),
            MetricsSnapshot(instrument_id=a, as_of=date(2025, 10, 1), metrics={}),
            MetricsSnapshot(instrument_id=a, as_of=date(2026, 11, 1), metrics={}),
            JobRequest(
                job="actualizar",
                params={},
                requested_at=NOW - timedelta(days=100),
                picked_at=NOW - timedelta(days=100),
                done_at=NOW - timedelta(days=100),
            ),
            JobRequest(job="actualizar", params={}, requested_at=NOW - timedelta(days=100)),
            News(
                instrument_id=a,
                url="https://x/vieja",
                published_at=NOW - timedelta(days=91),
                headline="vieja",
                source="finnhub",
            ),
            News(
                instrument_id=a,
                url="https://x/reciente",
                published_at=NOW - timedelta(days=5),
                headline="reciente",
                source="finnhub",
            ),
            *(
                IntradayQuote(
                    instrument_id=iid,
                    session_date=(NOW - timedelta(days=days)).date(),
                    quote_at=NOW - timedelta(days=days),
                    price=10.0,
                    source="yfinance",
                )
                for iid, days in ((a, 8), (b, 1))
            ),
            *(
                IntradayBar(
                    instrument_id=a, ts=NOW - timedelta(days=days), close=10.0, source="yfinance"
                )
                for days in (15, 13)
            ),
        ]
    )
    db_session.commit()
    expected = {r.id for r in (*batch, other, recent, fred)}
    gone = {old.id, stale.id}

    stats = cleanup(db_session, NOW)

    assert stats == {
        "raw_responses": 2,
        "api_calls": 1,
        "metrics_snapshot": 1,
        "job_requests": 1,
        "news": 1,
        "intraday_quotes": 1,
        "intraday_bars": 1,
    }
    assert db_session.scalars(select(IntradayBar.ts)).all() == [NOW - timedelta(days=13)]
    assert db_session.scalars(select(News.headline)).all() == ["reciente"]
    assert db_session.scalars(select(IntradayQuote.instrument_id)).all() == [b]
    kept = set(db_session.scalars(select(RawResponse.id)))
    assert kept == expected
    assert not kept & gone
    assert db_session.scalar(select(func.count()).select_from(JobRequest)) == 1
