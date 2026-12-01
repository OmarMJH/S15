"""FRED: series macro y tasa libre de riesgo (PLAN.md 1.14, D14).

Límite de 120 peticiones/min con API key gratuita; aquí se usan 1.5/s (90/min, PLAN.md 3.8).
Las observaciones faltantes llegan como "." y se descartan.
"""

from datetime import date
from typing import Any

from app.providers.base import (
    EmptyData,
    HttpProvider,
    InvalidResponse,
    NotConfigured,
    RateLimiter,
)
from app.providers.schemas import MacroObservationIn, MacroSeriesData

BASE_URL = "https://api.stlouisfed.org/fred"


class FredProvider(HttpProvider):
    name = "fred"

    def __init__(self, *, api_key: str | None, limiter: RateLimiter | None = None, **kwargs: Any):
        super().__init__(limiter=limiter or RateLimiter(rate=1.5, burst=3), **kwargs)
        self.api_key = api_key

    def _params(self, **extra: Any) -> dict[str, Any]:
        if not self.api_key:
            raise NotConfigured(self.name, "falta FRED_API_KEY en .env")
        return {"api_key": self.api_key, "file_type": "json", **extra}

    def get_series(self, series_id: str, start: date | None = None) -> MacroSeriesData:
        """Metadatos y observaciones de una serie; desde `start` para cargas incrementales."""
        info = self.get_json("series", f"{BASE_URL}/series", self._params(series_id=series_id))
        extra = {"series_id": series_id}
        if start is not None:
            extra["observation_start"] = start.isoformat()
        raw = self.get_json(
            "series/observations", f"{BASE_URL}/series/observations", self._params(**extra)
        )
        try:
            meta = (info.get("seriess") or [{}])[0]
            observations = [
                MacroObservationIn(date=date.fromisoformat(o["date"]), value=float(o["value"]))
                for o in raw["observations"]
                if o.get("value") not in (None, "", ".")
            ]
        except (KeyError, ValueError, TypeError, AttributeError) as exc:
            raise InvalidResponse(
                self.name, f"respuesta inesperada para {series_id}: {exc}"
            ) from exc
        if not observations and start is None:
            raise EmptyData(self.name, f"la serie {series_id} no tiene observaciones")
        return MacroSeriesData(
            series_id=series_id,
            title=meta.get("title"),
            units=meta.get("units"),
            frequency=meta.get("frequency_short") or meta.get("frequency"),
            observations=observations,
        )
