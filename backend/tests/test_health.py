from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import __version__
from app.db.session import get_session
from app.main import create_app


@pytest.mark.db
def test_health_ok_con_base_disponible(db_engine: Engine) -> None:
    client = TestClient(create_app())

    res = client.get("/api/health")

    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "ok", "version": __version__}


def test_health_degradado_si_la_base_falla() -> None:
    class BrokenSession:
        def execute(self, *_args: object, **_kwargs: object) -> None:
            raise OperationalError("SELECT 1", {}, Exception("conexión rechazada"))

    def broken_session() -> Iterator[Session]:
        yield BrokenSession()  # type: ignore[misc]

    app = create_app()
    app.dependency_overrides[get_session] = broken_session
    client = TestClient(app)

    res = client.get("/api/health")

    assert res.status_code == 503
    assert res.json()["status"] == "degraded"
    assert res.json()["database"] == "error"


def test_openapi_documenta_health() -> None:
    client = TestClient(create_app())

    spec = client.get("/api/openapi.json").json()

    assert "/api/health" in spec["paths"]
