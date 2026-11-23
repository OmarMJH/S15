from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.config import ConfigError, get_settings


@pytest.fixture
def clean_settings_cache() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.usefixtures("clean_settings_cache")
def test_falta_database_url_da_mensaje_claro(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)  # sin .env alrededor

    with pytest.raises(ConfigError, match="DATABASE_URL"):
        get_settings()


@pytest.mark.usefixtures("clean_settings_cache")
def test_lee_variables_del_entorno(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@h:5432/d")
    monkeypatch.setenv("SEC_USER_AGENT", "Prueba prueba@example.com")

    settings = get_settings()

    assert settings.database_url == "postgresql+psycopg://u:p@h:5432/d"
    assert settings.sec_user_agent == "Prueba prueba@example.com"
    assert settings.fred_api_key is None
    assert settings.jobs_timezone == "America/New_York"
