"""Configuración de la aplicación (PLAN.md 6.4).

Las variables se leen del entorno o de `.env` (en `backend/` o en la raíz del repo).
Si falta una obligatoria, la app no arranca y lo dice con un mensaje claro.
"""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

DEFAULT_ALLOWED_HOSTS = ["localhost", "127.0.0.1"]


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

    # Alertas por Telegram (opcional, PLAN.md 6.7): sin ambas, los avisos quedan solo en la app.
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None

    # Sentimiento de noticias (PLAN.md 3.4): modelo local que se descarga una vez (~83 MB) en
    # `models_dir` (vacía: ~/.cache/s15/models). Con `news_sentiment=false` no se califica.
    news_sentiment: bool = True
    models_dir: Path | None = None

    jobs_timezone: str = "America/New_York"
    # Respaldo semanal del job `mantenimiento` (PLAN.md 6.5). Sin `backup_dir` no se respalda.
    backup_dir: Path | None = None
    backup_copy_dir: Path | None = None
    backup_keep: int = 8
    frontend_dist: Path | None = None
    providers_config: Path | None = None
    log_level: str = "INFO"
    log_json: bool = True
    # Hosts con los que se abre la app, separados por coma (ver app/core/security.py).
    allowed_hosts: Annotated[list[str], NoDecode] = DEFAULT_ALLOWED_HOSTS

    @field_validator("backup_dir", "backup_copy_dir", "frontend_dist", "models_dir", mode="before")
    @classmethod
    def _empty_path_is_none(cls, value: Any) -> Any:
        """Una variable vacía (`BACKUP_COPY_DIR=`) es "sin configurar", no la carpeta actual."""
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def _split_hosts(cls, value: Any) -> Any:
        """`ALLOWED_HOSTS=localhost,mi-pc`; vacía, los de omisión."""
        if isinstance(value, str):
            return [h.strip() for h in value.split(",") if h.strip()] or list(DEFAULT_ALLOWED_HOSTS)
        return value

    @property
    def models_path(self) -> Path:
        """Carpeta de los modelos de NLP (se crea al descargar el primero)."""
        return self.models_dir or Path.home() / ".cache" / "s15" / "models"


class ConfigError(RuntimeError):
    """Falta o es inválida una variable de configuración."""


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        problems = []
        for err in exc.errors():
            name = ".".join(str(p) for p in err["loc"]).upper()
            problems.append(f"  - {name}: {err['msg']}")
        detail = "\n".join(problems)
        raise ConfigError(
            "Configuración inválida. Revisa tu .env (ver .env.example):\n" + detail
        ) from None
