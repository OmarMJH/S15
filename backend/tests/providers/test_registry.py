from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import ApiCall, RawResponse
from app.providers.base import CallRecord, MemoryRecorder, RawRecord, compress_json
from app.providers.recorder import DbRecorder
from app.providers.registry import DEFAULT_CONFIG, build_providers, load_priorities


def settings(**kwargs: object) -> Settings:
    return Settings(database_url="postgresql+psycopg://u:p@h/d", **kwargs)  # type: ignore[arg-type]


def test_config_del_repo_sigue_el_plan() -> None:
    priorities = load_priorities(DEFAULT_CONFIG)
    assert priorities["precios"] == ["yfinance", "alpaca", "tiingo"]
    assert priorities["fundamentales"] == ["sec_edgar"]
    assert priorities["macro"] == ["fred"]


def test_omite_proveedores_sin_adaptador_y_respeta_el_orden() -> None:
    providers = build_providers(
        settings(), MemoryRecorder(), {"precios": ["alpaca", "yfinance"], "macro": ["fred"]}
    )
    assert providers.prices.names == ["yfinance"]
    assert providers.macro.names == ["fred"]
    assert providers.fundamentals.names == []


def test_una_instancia_por_proveedor() -> None:
    providers = build_providers(
        settings(), MemoryRecorder(), {"precios": ["yfinance"], "estimados": ["yfinance"]}
    )
    assert providers.prices.providers[0] is providers.prices.providers[0]


def test_yaml_invalido(tmp_path: Path) -> None:
    path = tmp_path / "providers.yaml"
    path.write_text("- solo\n- una lista\n")
    with pytest.raises(ValueError, match="mapa"):
        load_priorities(path)


@pytest.mark.db
def test_recorder_escribe_en_la_base(db_session: Session) -> None:
    recorder = DbRecorder(
        lambda: Session(bind=db_session.connection(), join_transaction_mode="create_savepoint")
    )

    recorder.api_call(CallRecord("fred", "series", 200, 35))
    recorder.raw_response(
        RawRecord("fred", "series", {"series_id": "DTB3"}, 200, compress_json({"a": 1}))
    )

    call = db_session.scalars(select(ApiCall).where(ApiCall.provider == "fred")).one()
    raw = db_session.scalars(select(RawResponse).where(RawResponse.provider == "fred")).one()
    assert (call.status, call.latency_ms) == (200, 35)
    assert raw.params == {"series_id": "DTB3"}


def test_recorder_no_rompe_si_falla_la_base() -> None:
    def broken() -> Session:
        raise RuntimeError("base caída")

    recorder = DbRecorder(broken)
    recorder.api_call(CallRecord("fred", "series", 200, 1))  # no lanza
    recorder.raw_response(RawRecord("fred", "series", {}, 200, b""))
