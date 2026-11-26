from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.cli import renormalize_command
from app.providers.base import ProviderChain
from app.providers.registry import Providers
from app.services.fundamentals import refresh_fundamentals
from tests.normalization.factsbuilder import Facts
from tests.services.test_fundamentals import (
    FakeSec,
    fy_revenue,
    instrument,
    store_raw,
    submissions,
)

pytestmark = pytest.mark.db


def test_renormalize_reprocesa_y_reporta_faltantes(
    db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    sec = FakeSec(submissions())
    chain = ProviderChain("fundamentales", [sec])
    inst = instrument(db_session)
    refresh_fundamentals(db_session, chain, inst)
    corrected = Facts()
    corrected.add("Revenues", date(2024, 12, 31), 777, start=date(2024, 1, 1), form="10-K")
    store_raw(db_session, inst, corrected, cik=1)
    providers = Providers(
        prices=ProviderChain("precios", []),
        fundamentals=chain,
        macro=ProviderChain("macro", []),
    )

    failures = renormalize_command(db_session, providers, ["demo", "NOPE"])

    out = capsys.readouterr().out
    assert failures == 1
    assert "NOPE: sin datos de la SEC" in out
    assert "DEMO: updated" in out
    assert sec.facts_calls == 1
    assert fy_revenue(db_session, inst) == {date(2024, 12, 31): 777}
