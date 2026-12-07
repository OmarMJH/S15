"""Rankings relativos dentro de un universo y filtros del screener (PLAN.md 1.8, 1.11 y 3.3).

El universo es la lista de interés en la vista Lista, o el de cada fecha en el backtesting. Los
filtros y el orden repiten los de `frontend/src/lib/screener.ts`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.normalization.sectors import FINANCIERO, SERVICIOS_PUBLICOS


def magic_formula_ranks(
    candidates: Mapping[str, tuple[float, float]],
) -> dict[str, int]:
    """Ranking del Magic Formula de Greenblatt: {ticker: posición, 1 = mejor}.

    `candidates`: {ticker: (earnings yield, retorno sobre capital)} de los tickers que aplican.
    Cada métrica se ordena de mayor a menor (1 = la más alta); la suma de ambas posiciones da el
    orden final. Los empates se rompen con el earnings yield y luego por ticker.
    """
    ey_rank = _ranks({t: v[0] for t, v in candidates.items()})
    roc_rank = _ranks({t: v[1] for t, v in candidates.items()})
    order = sorted(candidates, key=lambda t: (ey_rank[t] + roc_rank[t], ey_rank[t], t))
    return {ticker: i for i, ticker in enumerate(order, start=1)}


def _ranks(values: Mapping[str, float]) -> dict[str, int]:
    """Posición de cada ticker de mayor a menor; los empates comparten la mejor posición."""
    ordered = sorted(values.items(), key=lambda kv: -kv[1])
    out: dict[str, int] = {}
    for i, (ticker, value) in enumerate(ordered, start=1):
        previous = ordered[i - 2] if i > 1 else None
        out[ticker] = out[previous[0]] if previous and previous[1] == value else i
    return out


MAGIC_EXCLUDED = frozenset({FINANCIERO, SERVICIOS_PUBLICOS})
NA_MAGIC_SECTOR = "el Magic Formula excluye financieras y servicios públicos"


def with_rankings(snaps: dict[int, dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Agrega `magic_formula_rank`: posición dentro de la lista (es relativo, no se guarda)."""
    out = {
        iid: {**s, "values": {**s.get("values", {})}, "na": {**s.get("na", {})}}
        for iid, s in snaps.items()
    }
    candidates: dict[str, tuple[float, float]] = {}
    for iid, snap in out.items():
        values, na = snap["values"], snap["na"]
        ey, roc = values.get("earnings_yield"), values.get("return_on_capital")
        if snap.get("sector") in MAGIC_EXCLUDED:
            na["magic_formula_rank"] = NA_MAGIC_SECTOR
        elif ey is None or roc is None:
            na["magic_formula_rank"] = na.get("earnings_yield") or na.get(
                "return_on_capital", "faltan datos"
            )
        else:
            candidates[str(iid)] = (ey, roc)
    ranks = magic_formula_ranks(candidates)
    for iid, snap in out.items():
        rank = ranks.get(str(iid))
        snap["values"]["magic_formula_rank"] = float(rank) if rank is not None else None
    return out


# --- Filtros y orden (los mismos que aplica el navegador en `lib/screener.ts`) -------------


@dataclass(frozen=True)
class ScreenItem:
    """Lo que el screener ve de un ticker: valores, señales y categorías."""

    ticker: str
    values: Mapping[str, float | None]
    flags: Mapping[str, bool | None]
    sector: str | None = None
    altman_zone: str | None = None
    tags: tuple[str, ...] = ()

    def categories(self, name: str) -> list[str]:
        if name == "tags":
            return list(self.tags)
        value = self.sector if name == "sector" else self.altman_zone
        return [value] if value else []


def matches(item: ScreenItem, flt: Mapping[str, Any]) -> bool:
    """Un filtro de rango incluye sus extremos y un N/A no lo cumple; una señal debe ser sí."""
    kind = flt["kind"]
    if kind == "range":
        value = item.values.get(flt["field"])
        if value is None:
            return False
        low, high = flt.get("min"), flt.get("max")
        return (low is None or value >= low) and (high is None or value <= high)
    if kind == "flag":
        return item.flags.get(flt["field"]) is True
    have = item.categories(flt["field"])
    return any(v in have for v in flt["values"])


def sort_items(items: Sequence[ScreenItem], field: str, desc: bool = False) -> list[ScreenItem]:
    """Orden por un campo con los N/A siempre al final; los empates, por ticker."""

    def key(item: ScreenItem) -> Any:
        if field == "ticker":
            return item.ticker
        if field == "sector":
            return item.sector or ""
        return item.values.get(field)

    present = [i for i in items if key(i) is not None]
    missing = [i for i in items if key(i) is None]
    present.sort(key=lambda i: i.ticker)
    present.sort(key=key, reverse=desc)
    return present + sorted(missing, key=lambda i: i.ticker)
