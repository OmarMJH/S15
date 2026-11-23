from datetime import date, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    CorporateAction,
    DataIssue,
    Instrument,
    MacroObservation,
    MacroSeries,
    PriceDaily,
)
from app.db.upsert import upsert
from app.providers.base import AllProvidersFailed, EmptyData, ProviderChain
from app.providers.schemas import (
    CorporateActionIn,
    MacroObservationIn,
    MacroSeriesData,
    PriceBar,
    PriceHistory,
)
from app.services.freshness import get_freshness
from app.services.macro import refresh_series
from app.services.prices import refresh_prices

pytestmark = pytest.mark.db


def bars(start: date, n: int, close: float = 100.0) -> list[PriceBar]:
    days = [
        start + timedelta(days=i) for i in range(n * 2) if (start + timedelta(days=i)).weekday() < 5
    ]
    return [
        PriceBar(
            date=d,
            open=close,
            high=close + 1,
            low=close - 1,
            close=close,
            adj_close=close,
            volume=10,
        )
        for d in days[:n]
    ]


class FakePrices:
    def __init__(self, name: str = "fake") -> None:
        self.name = name
        self.calls: list[date | None] = []
        self.full: PriceHistory | None = None
        self.partial: PriceHistory | None = None
        self.error: Exception | None = None

    def get_history(
        self, symbol: str, start: date | None = None, *, instrument_id: int | None = None
    ) -> PriceHistory:
        self.calls.append(start)
        if self.error:
            raise self.error
        result = self.full if start is None else self.partial
        assert result is not None
        return result


def instrument(session: Session, symbol: str = "TST") -> Instrument:
    upsert(session, Instrument, [{"symbol": symbol, "type": "stock"}])
    return session.scalars(select(Instrument).where(Instrument.symbol == symbol)).one()


def count(session: Session, model: type, instrument_id: int) -> int:
    return (
        session.scalar(
            select(func.count()).select_from(model).where(model.instrument_id == instrument_id)
        )
        or 0
    )


def test_carga_inicial_completa_y_luego_incremental(db_session: Session) -> None:
    inst = instrument(db_session)
    provider = FakePrices()
    provider.full = PriceHistory(symbol="TST", bars=bars(date(2024, 1, 1), 30))
    chain = ProviderChain("precios", [provider])

    first = refresh_prices(db_session, chain, inst)

    assert first.full_reload
    assert first.bars == 30
    assert count(db_session, PriceDaily, inst.id) == 30
    last = db_session.scalar(
        select(func.max(PriceDaily.date)).where(PriceDaily.instrument_id == inst.id)
    )
    assert last is not None

    provider.partial = PriceHistory(
        symbol="TST", bars=bars(last - timedelta(days=3), 5, close=101.0)
    )
    second = refresh_prices(db_session, chain, inst)

    assert not second.full_reload
    assert provider.calls == [None, last - timedelta(days=15)]
    freshness = get_freshness(db_session, inst.id, "prices")
    assert freshness is not None
    assert (freshness.source, freshness.last_error) == ("fake", None)


def test_dividendo_nuevo_recarga_el_historial(db_session: Session) -> None:
    inst = instrument(db_session)
    provider = FakePrices()
    history = bars(date(2024, 1, 1), 30)
    provider.full = PriceHistory(symbol="TST", bars=history)
    chain = ProviderChain("precios", [provider])
    refresh_prices(db_session, chain, inst)

    dividend = CorporateActionIn(date=history[-1].date, type="dividend", value=0.25)
    provider.partial = PriceHistory(symbol="TST", bars=history[-5:], actions=[dividend])
    provider.full = PriceHistory(symbol="TST", bars=history, actions=[dividend])

    result = refresh_prices(db_session, chain, inst)

    assert result.full_reload
    assert provider.calls[-1] is None  # la última llamada fue el historial completo
    assert count(db_session, CorporateAction, inst.id) == 1


def test_usa_el_respaldo_y_registra_issues(db_session: Session) -> None:
    inst = instrument(db_session)
    broken, backup = FakePrices("roto"), FakePrices("respaldo")
    broken.error = EmptyData("roto", "vacío")
    jumpy = bars(date(2024, 1, 1), 3)
    jumpy[2] = jumpy[2].model_copy(update={"close": 300.0, "adj_close": 300.0, "high": 301.0})
    backup.full = PriceHistory(symbol="TST", bars=jumpy)

    result = refresh_prices(db_session, ProviderChain("precios", [broken, backup]), inst)

    assert result.provider == "respaldo"
    stored = db_session.scalars(
        select(PriceDaily.source).where(PriceDaily.instrument_id == inst.id)
    ).all()
    assert set(stored) == {"respaldo"}
    checks = db_session.scalars(
        select(DataIssue.check).where(DataIssue.instrument_id == inst.id)
    ).all()
    assert "salto_sin_split" in checks


def test_si_todos_fallan_conserva_datos_y_registra_el_error(db_session: Session) -> None:
    inst = instrument(db_session)
    provider = FakePrices()
    provider.full = PriceHistory(symbol="TST", bars=bars(date(2024, 1, 1), 5))
    chain = ProviderChain("precios", [provider])
    refresh_prices(db_session, chain, inst)

    provider.error = EmptyData("fake", "vacío")
    with pytest.raises(AllProvidersFailed):
        refresh_prices(db_session, chain, inst)

    assert count(db_session, PriceDaily, inst.id) == 5
    freshness = get_freshness(db_session, inst.id, "prices")
    assert freshness is not None
    assert freshness.last_success_at is not None  # el último éxito se conserva
    assert freshness.last_error is not None
    assert "vacío" in freshness.last_error


class FakeMacro:
    name = "fred"

    def __init__(self) -> None:
        self.calls: list[date | None] = []

    def get_series(self, series_id: str, start: date | None = None) -> MacroSeriesData:
        self.calls.append(start)
        first = start or date(2024, 1, 2)
        return MacroSeriesData(
            series_id=series_id,
            title="3-Month Treasury Bill",
            units="Percent",
            frequency="D",
            observations=[MacroObservationIn(date=first, value=5.25)],
        )


def test_serie_macro_inicial_y_luego_incremental(db_session: Session) -> None:
    provider = FakeMacro()
    chain = ProviderChain("macro", [provider])

    refresh_series(db_session, chain, "DTB3")
    refresh_series(db_session, chain, "DTB3")

    assert provider.calls == [None, date(2024, 1, 3)]
    assert db_session.get(MacroSeries, "DTB3") is not None
    total = db_session.scalar(
        select(func.count())
        .select_from(MacroObservation)
        .where(MacroObservation.series_id == "DTB3")
    )
    assert total == 2
    assert get_freshness(db_session, None, "macro:DTB3") is not None
