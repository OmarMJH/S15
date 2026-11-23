"""Configuración común de pruebas.

La base de pruebas sale de TEST_DATABASE_URL o, si no existe, del DATABASE_URL de `.env`
cambiando el nombre de la base por `s15_test`. Se fija antes de importar la app.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _test_database_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    base = os.environ.get("DATABASE_URL") or dotenv_values(_REPO_ROOT / ".env").get("DATABASE_URL")
    if not base:
        return "postgresql+psycopg://s15:s15@localhost:5432/s15_test"
    return make_url(base).set(database="s15_test").render_as_string(hide_password=False)


TEST_DATABASE_URL = _test_database_url()
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("LOG_JSON", "false")


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    """Motor contra la base de pruebas. Sin base: se salta en local y falla en CI."""
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except OperationalError as exc:
        engine.dispose()
        if os.environ.get("CI"):
            raise
        pytest.skip(f"Base de pruebas no disponible ({exc.orig.__class__.__name__}); `make db`")
    yield engine
    engine.dispose()
