"""Configuración de la aplicación (PLAN.md 6.4).

Las variables se leen del entorno o de `.env` (en `backend/` o en la raíz del repo).
Si falta una obligatoria, la app no arranca y lo dice con un mensaje claro.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Obligatoria
    database_url: str

    # Proveedores: opcionales al arrancar; cada proveedor avisa si le falta la suya.
    sec_user_agent: str | None = None
    fred_api_key: str | None = None
    finnhub_api_key: str | None = None
    alpaca_api_key_id: str | None = None
    alpaca_api_secret_key: str | None = None
    tiingo_api_key: str | None = None

    jobs_timezone: str = "America/New_York"
    frontend_dist: Path | None = None
    providers_config: Path | None = None
    log_level: str = "INFO"
    log_json: bool = True


class ConfigError(RuntimeError):
    """Falta o es inválida una variable de configuración."""


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()  # type: ignore[call-arg]  # los valores vienen del entorno
    except ValidationError as exc:
        problems = []
        for err in exc.errors():
            name = ".".join(str(p) for p in err["loc"]).upper()
            problems.append(f"  - {name}: {err['msg']}")
        detail = "\n".join(problems)
        raise ConfigError(
            "Configuración inválida. Revisa tu .env (ver .env.example):\n" + detail
        ) from None
