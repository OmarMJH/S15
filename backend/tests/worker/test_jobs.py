"""Job de precios y macro con proveedores falsos: cuenta exactamente qué se pide."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Instrument, JobRequest, MetricsSnapshot, RawResponse
from app.services import freshness, pit
from app.services import watchlist as wl
from app.worker.jobs import (
    ANALYSTS_AND_EVENTS,
    FILINGS,
    JOBS,
    MAINTENANCE,
    PRICES_AND_MACRO,
    prices_and_macro,
)
from app.worker.runner import REFRESH_JOB, JobContext, mark_interrupted, run_pending
from tests.api.conftest import Fakes, demo_facts
from tests.normalization.factsbuilder import sec_payload
from tests.worker.helpers import FRIDAY_SLOT, THURSDAY, THURSDAY_SLOT, WEDNESDAY_SLOT, Clock

pytestmark = pytest.mark.db


@pytest.fixture(autouse=True)
def solo_lo_basico(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin los índices, ETFs y series del dashboard: estas pruebas cuentan cada llamada."""
    from app.worker import jobs

    monkeypatch.setattr(jobs, "MARKET_SYMBOLS", [])
    monkeypatch.setattr(jobs, "ALL_SERIES", ["DTB3", "DGS10"])


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    """Reloj compartido por el worker y `data_freshness`."""
    clock = Clock(FRIDAY_SLOT + timedelta(minutes=1))
    monkeypatch.setattr(freshness, "_now", clock)
    return clock


def test_wsl_cerrado_varios_dias_descarga_una_sola_vez(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.last_day = date(2025, 2, 28)
    providers = fakes.providers()

    # Viernes: carga inicial del benchmark y de la tasa libre de riesgo.
    (friday,) = run_pending(db_session, providers, [PRICES_AND_MACRO], clock)
    assert friday.status == "success"
    assert friday.stats == {
        "fresh": 0,
        "updated": 3,  # SPY, DTB3 y DGS10
        "failed": 0,
        "not_configured": 0,
        "snapshots": 0,
    }
    assert fakes.prices.calls == [("SPY", None)]
    assert [s for s, _ in fakes.macro.calls] == ["DTB3", "DGS10"]

    # WSL cerrado lunes, martes y miércoles; se abre el jueves a las 10:00 ET.
    fakes.prices.calls.clear()
    fakes.macro.calls.clear()
    fakes.prices.last_day = date(2025, 3, 5)
    clock.now = THURSDAY

    (recovery,) = run_pending(db_session, providers, [PRICES_AND_MACRO], clock)
    assert recovery.scheduled_for == WEDNESDAY_SLOT
    assert recovery.stats["updated"] == 3
    assert fakes.prices.calls == [("SPY", date(2025, 2, 28) - timedelta(days=15))]
    assert len(fakes.macro.calls) == 2

    # Los ciclos de cada minuto ya no piden nada.
    for _ in range(5):
        clock.advance(minutes=1)
        assert run_pending(db_session, providers, [PRICES_AND_MACRO], clock) == []
    assert len(fakes.prices.calls) == 1
    assert len(fakes.macro.calls) == 2


def test_lo_que_ya_esta_al_dia_no_se_pide(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.last_day = date(2025, 3, 6)
    providers = fakes.providers()
    clock.now = THURSDAY_SLOT - timedelta(minutes=5)  # 18:25 ET, ya se publicó el cierre
    ctx = JobContext(now=clock.now, slot=WEDNESDAY_SLOT)
    assert prices_and_macro(db_session, providers, ctx).stats["updated"] == 3
    fakes.prices.calls.clear()
    fakes.macro.calls.clear()

    # A las 18:30 toca el horario de hoy, pero los datos ya están al día.
    clock.now = THURSDAY_SLOT + timedelta(minutes=1)
    (run,) = run_pending(db_session, providers, [PRICES_AND_MACRO], clock)

    assert run.stats == {
        "fresh": 1,
        "updated": 2,
        "failed": 0,
        "not_configured": 0,
        "snapshots": 0,
    }
    assert fakes.prices.calls == []
    # Las tasas se revisaron antes del horario de hoy, así que se vuelven a pedir.
    assert len(fakes.macro.calls) == 2


def test_sin_fred_no_cuenta_como_falla(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.last_day = date(2025, 2, 28)
    fakes.macro.configured = False

    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "success"
    assert run.stats["not_configured"] == 2


def test_si_todo_falla_queda_en_error(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.fail = True
    fakes.macro.fail = True

    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "error"
    assert run.stats["failed"] == 3
    assert run.error is not None
    assert run.error.startswith("SPY: No se pudieron obtener precios de SPY")
    assert "DTB3: sin datos de DTB3" in run.error
    assert "DGS10: sin datos de DGS10" in run.error


def test_si_falla_una_parte_queda_parcial(db_session: Session, clock: Clock) -> None:
    fakes = Fakes()
    fakes.prices.last_day = date(2025, 2, 28)
    fakes.macro.fail = True

    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "partial"
    assert run.stats == {
        "fresh": 0,
        "updated": 1,
        "failed": 2,
        "not_configured": 0,
        "snapshots": 0,
    }


# --- Lista de interés, filings y "Actualizar ahora" --------------------------------------

# Lunes 3-mar-2025, 17:00 ET (= `tests.api.conftest.NOW`): ya se publicó el cierre del día.
MONDAY_5PM = datetime(2025, 3, 3, 22, 0, tzinfo=UTC)


def _with_demo(db_session: Session, clock: Clock, *symbols: str) -> Fakes:
    """DEMO (y `symbols`) en la lista, con datos cargados el lunes a las 17:00 ET."""
    fakes = Fakes()
    clock.now = MONDAY_5PM
    for symbol in ("DEMO", *symbols):
        wl.add(db_session, fakes.providers(), symbol, clock.now)
    fakes.prices.calls.clear()
    fakes.macro.calls.clear()
    fakes.sec.submissions_calls = 0
    fakes.sec.facts_calls = 0
    return fakes


def _snapshots(db_session: Session) -> list[tuple[str, date]]:
    rows = db_session.execute(
        select(Instrument.symbol, MetricsSnapshot.as_of)
        .join(Instrument, Instrument.id == MetricsSnapshot.instrument_id)
        .order_by(Instrument.symbol, MetricsSnapshot.as_of)
    )
    return [(s, d) for s, d in rows]


def test_precios_de_la_lista_y_snapshot(db_session: Session, clock: Clock) -> None:
    fakes = _with_demo(db_session, clock)
    assert _snapshots(db_session) == [("DEMO", date(2025, 3, 3))]

    # El miércoles a las 10:00 ET: dos cierres nuevos para DEMO y el benchmark.
    fakes.prices.last_day = date(2025, 3, 4)
    clock.now = datetime(2025, 3, 5, 15, 0, tzinfo=UTC)
    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "success"
    assert run.stats["updated"] == 4  # SPY, DEMO, DTB3 y DGS10
    assert run.stats["snapshots"] == 1
    assert sorted(s for s, _ in fakes.prices.calls) == ["DEMO", "SPY"]
    assert _snapshots(db_session) == [("DEMO", date(2025, 3, 3)), ("DEMO", date(2025, 3, 4))]


def test_filings_una_revision_por_horario(db_session: Session, clock: Clock) -> None:
    fakes = _with_demo(db_session, clock, "SPY")
    providers = fakes.providers()

    # Lunes 17:00: la ficha ya revisó la SEC después del horario de las 07:00.
    (monday,) = run_pending(db_session, providers, [FILINGS], clock)
    assert (monday.stats["fresh"], monday.stats["skipped"]) == (1, 1)  # SPY es ETF
    assert fakes.sec.submissions_calls == 0

    # Martes 08:00 ET: toca revisar; sin filing nuevo no se descarga companyfacts.
    clock.now = datetime(2025, 3, 4, 13, 0, tzinfo=UTC)
    (tuesday,) = run_pending(db_session, providers, [FILINGS], clock)
    assert tuesday.stats["unchanged"] == 1
    assert (fakes.sec.submissions_calls, fakes.sec.facts_calls) == (1, 0)
    assert run_pending(db_session, providers, [FILINGS], clock) == []

    # Miércoles: hay un 10-Q nuevo, así que se recalculan fundamentales y snapshot.
    fakes.sec.latest_filing = date(2025, 3, 4)
    clock.now = datetime(2025, 3, 5, 13, 0, tzinfo=UTC)
    (wednesday,) = run_pending(db_session, providers, [FILINGS], clock)
    assert wednesday.stats["updated"] == 1
    assert wednesday.stats["snapshots"] == 1
    assert (fakes.sec.submissions_calls, fakes.sec.facts_calls) == (2, 1)


def test_filings_calcula_los_estados_point_in_time_que_faltan(
    db_session: Session, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    fakes = _with_demo(db_session, clock, "SPY")
    demo = db_session.scalars(select(Instrument).where(Instrument.symbol == "DEMO")).one()
    db_session.add(
        RawResponse(
            provider="sec_edgar",
            endpoint="companyfacts",
            params={},
            instrument_id=demo.id,
            status=200,
            payload=sec_payload(demo_facts()),
        )
    )
    db_session.commit()
    clock.now = datetime(2025, 3, 4, 13, 0, tzinfo=UTC)

    (first,) = run_pending(db_session, fakes.providers(), [FILINGS], clock)

    assert first.stats["pit"] == len(pit.filing_dates(demo_facts()))
    assert pit.load_history(db_session, demo.id)

    # Al día siguiente no falta ninguno; si uno falla, el job lo reporta y sigue.
    monkeypatch.setattr(pit, "refresh", _fail)
    clock.now = datetime(2025, 3, 5, 13, 0, tzinfo=UTC)
    (second,) = run_pending(db_session, fakes.providers(), [FILINGS], clock)
    assert "pit" not in second.stats
    assert second.error == "DEMO: falló el cálculo point-in-time (ver los logs)"


def _fail(session: Session, inst: Instrument) -> pit.PitRefresh:
    if inst.symbol == "DEMO":
        raise RuntimeError("falla de prueba")
    return pit.PitRefresh(0, None)


def test_filings_sin_sec_no_cuenta_como_falla(db_session: Session, clock: Clock) -> None:
    fakes = _with_demo(db_session, clock)
    fakes.sec.configured = False
    clock.now = datetime(2025, 3, 4, 13, 0, tzinfo=UTC)

    (run,) = run_pending(db_session, fakes.providers(), [FILINGS], clock)

    assert run.status == "success"
    assert run.stats["not_configured"] == 1


def test_actualizar_ahora_corre_una_vez_y_cubre_el_horario(
    db_session: Session, clock: Clock
) -> None:
    fakes = _with_demo(db_session, clock)
    providers = fakes.providers()
    clock.now = datetime(2025, 3, 4, 13, 0, tzinfo=UTC)  # martes 08:00 ET
    request = JobRequest(job=REFRESH_JOB, params={}, requested_at=clock.now)
    db_session.add(request)
    db_session.commit()

    clock.advance(seconds=40)
    runs = run_pending(db_session, providers, [FILINGS, PRICES_AND_MACRO], clock)

    assert [(r.job, r.request_id) for r in runs] == [
        ("filings", request.id),
        ("precios_macro", request.id),
    ]
    assert all(r.scheduled_for == request.requested_at for r in runs)
    db_session.refresh(request)
    assert request.picked_at is not None
    assert request.done_at is not None
    assert fakes.sec.submissions_calls == 1  # la solicitud fuerza la revisión de la SEC
    assert fakes.prices.calls == []  # los precios ya tenían el último cierre

    # Ya cubrió los horarios pendientes: el siguiente ciclo no corre nada.
    clock.advance(minutes=1)
    assert run_pending(db_session, providers, [FILINGS, PRICES_AND_MACRO], clock) == []


def test_solicitud_cortada_se_cierra(db_session: Session, clock: Clock) -> None:
    request = JobRequest(
        job=REFRESH_JOB, params={}, requested_at=THURSDAY, picked_at=THURSDAY, done_at=None
    )
    db_session.add(request)
    db_session.commit()
    clock.now = THURSDAY + timedelta(hours=1)

    mark_interrupted(db_session, clock.now)

    db_session.refresh(request)
    assert request.done_at == clock.now


def test_mantenimiento_no_entra_en_actualizar_ahora() -> None:
    assert [job.name for job in JOBS if job.manual] == [
        "filings",
        "precios_macro",
        "analistas_eventos",
        "cotizaciones",
    ]
    assert MAINTENANCE.schedule.describe() == "cada domingo, 03:00 (Nueva York)"


class _BackupSettings:
    def __init__(self, backup_dir: object) -> None:
        self.database_url = "postgresql+psycopg://u:p@db:5432/s15"
        self.backup_dir = backup_dir
        self.backup_copy_dir = None
        self.backup_keep = 8


def test_mantenimiento_respalda_y_avisa_si_falla(
    db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from app.services.backup import BackupError, BackupResult
    from app.worker import jobs

    ctx = JobContext(now=FRIDAY_SLOT, slot=FRIDAY_SLOT)
    monkeypatch.setattr(jobs, "get_settings", lambda: _BackupSettings(None))
    skipped = jobs.maintenance(db_session, Fakes().providers(), ctx)
    assert (skipped.status, skipped.stats["backup"]) == ("success", "sin configurar")

    monkeypatch.setattr(jobs, "get_settings", lambda: _BackupSettings(tmp_path))
    monkeypatch.setattr(
        jobs,
        "run_backup",
        lambda **kw: BackupResult("s15-x.dump", 2_500_000, True, None, 1),
    )
    ok = jobs.maintenance(db_session, Fakes().providers(), ctx)
    assert ok.status == "success"
    assert (ok.stats["backup"], ok.stats["backup_mb"], ok.stats["backups_removed"]) == (
        "s15-x.dump",
        2.5,
        1,
    )

    monkeypatch.setattr(
        jobs,
        "run_backup",
        lambda **kw: BackupResult("s15-x.dump", 1, False, "FileNotFoundError: no existe", 0),
    )
    copy_failed = jobs.maintenance(db_session, Fakes().providers(), ctx)
    assert copy_failed.status == "partial"
    assert copy_failed.error == "Copia del respaldo: FileNotFoundError: no existe"

    def fail(**kw: object) -> BackupResult:
        raise BackupError("pg_dump no está instalado")

    monkeypatch.setattr(jobs, "run_backup", fail)
    failed = jobs.maintenance(db_session, Fakes().providers(), ctx)
    assert (failed.status, failed.error) == ("partial", "Respaldo: pg_dump no está instalado")
    assert failed.stats["raw_responses"] == 0


def test_analistas_y_eventos_de_la_lista(db_session: Session, clock: Clock) -> None:
    from app.worker.jobs import analysts_and_events

    fakes = _with_demo(db_session, clock, "SPY")  # SPY es ETF: no tiene perfil ni analistas
    assert fakes.finnhub.profile_calls == ["DEMO"]  # al agregarlo a la lista
    fakes.finnhub.profile_calls.clear()

    clock.now = datetime(2025, 3, 4, 12, 0, tzinfo=UTC)  # martes 07:00 ET
    (first,) = run_pending(db_session, fakes.providers(), [ANALYSTS_AND_EVENTS], clock)

    assert first.status == "success"
    assert first.stats == {
        "fresh": 0,
        "updated": 1,
        "failed": 0,
        "not_configured": 0,
        # El perfil ya estaba, pero los 2 titulares nuevos cambian el índice de sentimiento.
        "snapshots": 1,
        "sentiment_scored": 2,
    }
    assert (fakes.finnhub.profile_calls, fakes.finnhub.peer_calls) == ([], ["DEMO"])
    daily = {"recommendation": 1, "earnings": 1, "calendar": 1, "insiders": 1, "news": 1}
    assert fakes.finnhub.calls == daily
    assert fakes.yahoo.calls == {"info": 1, "estimates": 1, "holders": 1}
    assert fakes.finnhub.insider_since == [date(2023, 3, 5)]  # 2 años la primera vez

    # Dos horas después (ej. «Actualizar ahora»): todo al día.
    again = analysts_and_events(
        db_session,
        fakes.providers(),
        JobContext(now=clock.now + timedelta(hours=2), slot=clock.now),
    )
    assert (again.stats["fresh"], again.stats["updated"]) == (1, 0)
    assert (again.stats["sentiment_scored"], again.stats["snapshots"]) == (0, 0)

    # Al día siguiente: lo diario se vuelve a pedir; pares (7 días) e institucionales no.
    clock.now = datetime(2025, 3, 5, 12, 0, tzinfo=UTC)
    (second,) = run_pending(db_session, fakes.providers(), [ANALYSTS_AND_EVENTS], clock)
    assert second.stats["updated"] == 1
    assert fakes.finnhub.calls == dict.fromkeys(daily, 2)
    assert fakes.yahoo.calls == {"info": 2, "estimates": 2, "holders": 1}
    assert fakes.finnhub.peer_calls == ["DEMO"]
    assert fakes.finnhub.insider_since[-1] == date(2025, 1, 21)  # último filing − 30 días

    clock.now = datetime(2025, 3, 12, 12, 0, tzinfo=UTC)  # 8 días después, sin key de Finnhub
    fakes.finnhub.configured = False
    (third,) = run_pending(db_session, fakes.providers(), [ANALYSTS_AND_EVENTS], clock)
    assert third.status == "success"
    assert third.stats["not_configured"] == 1
    assert fakes.yahoo.calls["holders"] == 2


def test_el_job_de_precios_cubre_el_dashboard(
    db_session: Session, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services.market import ALL_SERIES, MARKET_SYMBOLS
    from app.worker import jobs

    monkeypatch.setattr(jobs, "MARKET_SYMBOLS", MARKET_SYMBOLS)
    monkeypatch.setattr(jobs, "ALL_SERIES", ALL_SERIES)
    fakes = Fakes()

    (run,) = run_pending(db_session, fakes.providers(), [PRICES_AND_MACRO], clock)

    assert run.status == "success"
    assert sorted(s for s, _ in fakes.prices.calls) == sorted(MARKET_SYMBOLS)  # SPY incluido
    assert [s for s, _ in fakes.macro.calls] == ALL_SERIES
    assert len(ALL_SERIES) == 17  # DFF diaria; FEDFUNDS (mensual) no hace falta
