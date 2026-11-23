"""Arma las cadenas de proveedores según `config/providers.yaml` (PLAN.md 2.4).

Agregar un proveedor = escribir su adaptador + registrarlo en `_FACTORIES` + agregarlo al YAML
+ poner su API key en `.env`.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import yaml

from app.core.config import Settings, get_settings
from app.providers.base import NamedProvider, ProviderChain, Recorder
from app.providers.fred import FredProvider
from app.providers.schemas import (
    CompanyFacts,
    CompanySubmissions,
    MacroSeriesData,
    PriceHistory,
    TickerEntry,
)
from app.providers.sec_edgar import SecEdgarProvider
from app.providers.yfinance_provider import YFinanceProvider

log = logging.getLogger(__name__)

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "config" / "providers.yaml"


class PriceProvider(NamedProvider, Protocol):
    def get_history(
        self, symbol: str, start: date | None = None, *, instrument_id: int | None = None
    ) -> PriceHistory: ...


class FundamentalsProvider(NamedProvider, Protocol):
    def get_ticker_catalog(self) -> list[TickerEntry]: ...
    def get_submissions(
        self, cik: int, *, instrument_id: int | None = None
    ) -> CompanySubmissions: ...
    def get_company_facts(self, cik: int, *, instrument_id: int | None = None) -> CompanyFacts: ...


class MacroProvider(NamedProvider, Protocol):
    def get_series(self, series_id: str, start: date | None = None) -> MacroSeriesData: ...


@dataclass(frozen=True)
class Providers:
    prices: ProviderChain[PriceProvider]
    fundamentals: ProviderChain[FundamentalsProvider]
    macro: ProviderChain[MacroProvider]


def load_priorities(path: Path | None = None) -> dict[str, list[str]]:
    data: Any = yaml.safe_load((path or DEFAULT_CONFIG).read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: se esperaba un mapa dataset → [proveedores]")
    return {str(k): [str(p) for p in (v or [])] for k, v in data.items()}


def _factories(settings: Settings, recorder: Recorder) -> dict[str, Callable[[], Any]]:
    return {
        "yfinance": lambda: YFinanceProvider(recorder=recorder),
        "sec_edgar": lambda: SecEdgarProvider(
            user_agent=settings.sec_user_agent, recorder=recorder
        ),
        "fred": lambda: FredProvider(api_key=settings.fred_api_key, recorder=recorder),
    }


def build_providers(
    settings: Settings,
    recorder: Recorder,
    priorities: dict[str, list[str]] | None = None,
    *,
    overrides: dict[str, Any] | None = None,
) -> Providers:
    """Crea una instancia por proveedor (comparten limitador) y las ordena por dataset.

    `overrides` reemplaza instancias por nombre (útil en pruebas).
    """
    priorities = (
        priorities if priorities is not None else load_priorities(settings.providers_config)
    )
    factories = _factories(settings, recorder)
    instances: dict[str, Any] = dict(overrides or {})

    def chain(dataset: str) -> list[Any]:
        selected = []
        for name in priorities.get(dataset, []):
            if name not in instances:
                if name not in factories:
                    log.warning(
                        "proveedor sin adaptador; se omite",
                        extra={"provider": name, "dataset": dataset},
                    )
                    continue
                instances[name] = factories[name]()
            selected.append(instances[name])
        return selected

    return Providers(
        prices=ProviderChain("precios", chain("precios")),
        fundamentals=ProviderChain("fundamentales", chain("fundamentales")),
        macro=ProviderChain("macro", chain("macro")),
    )


@lru_cache
def get_providers() -> Providers:
    """Proveedores del proceso, con bitácora en la base."""
    from app.db.session import get_sessionmaker
    from app.providers.recorder import DbRecorder

    return build_providers(get_settings(), DbRecorder(get_sessionmaker()))
