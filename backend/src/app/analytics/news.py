"""Sentimiento de noticias (PLAN.md 1.12 y 3.4): relevancia de cada titular y resumen por día.

El modelo (`services/sentiment.py`) califica el tono de cada titular como positivo, neutral o
negativo, con un puntaje P(positivo) − P(negativo) entre −1 y 1. Finnhub asigna a un ticker
muchas notas que no hablan de él (listas de acciones, otras empresas del sector), así que el
índice cuenta solo los titulares que mencionan a la empresa: su ticker o su nombre.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

Label = Literal["positiva", "neutral", "negativa"]
LABELS: tuple[Label, ...] = ("positiva", "neutral", "negativa")

# Con menos titulares que mencionen a la empresa, el promedio no dice nada: N/A.
MIN_NEWS = 3
# Los días de las noticias se cuentan en la hora del mercado.
MARKET_TZ = ZoneInfo("America/New_York")

# Palabras que no forman parte del nombre con el que se menciona a la empresa.
_SUFFIXES = frozenset(
    {
        "INC",
        "INCORPORATED",
        "CORP",
        "CORPORATION",
        "CO",
        "COMPANY",
        "COS",
        "LTD",
        "LIMITED",
        "PLC",
        "NV",
        "SA",
        "AG",
        "SE",
        "HOLDING",
        "HOLDINGS",
        "GROUP",
        "PBC",
        "LP",
        "LLC",
        "THE",
        "CLASS",
        "A",
        "B",
        "C",
        "NEW",
        "DE",
        "TRUST",
        "FUND",
        "ETF",
    }
)
# Primeras palabras demasiado comunes para identificar a la empresa por sí solas.
_GENERIC = frozenset(
    {
        "ADVANCED",
        "AMERICAN",
        "APPLIED",
        "BANK",
        "CAPITAL",
        "CENTRAL",
        "CITIZENS",
        "DIGITAL",
        "DOMINION",
        "EASTERN",
        "ELECTRONIC",
        "ENERGY",
        "FIRST",
        "GENERAL",
        "GLOBAL",
        "HEALTH",
        "INTERNATIONAL",
        "LIFE",
        "MARATHON",
        "NATIONAL",
        "NORTHERN",
        "PACIFIC",
        "PUBLIC",
        "REAL",
        "ROYAL",
        "SOUTHERN",
        "UNITED",
        "UNIVERSAL",
        "WESTERN",
    }
)
_APOSTROPHES = re.compile(r"['’]")


def company_aliases(name: str | None, extra: Iterable[str] = ()) -> list[str]:
    """Nombres con los que un titular menciona a la empresa, sin el ticker.

    "NVIDIA CORP" → ["NVIDIA"]; "EXXON MOBIL CORP" → ["EXXON MOBIL", "EXXON"];
    "ADVANCED MICRO DEVICES INC" → ["ADVANCED MICRO DEVICES"] (la primera palabra es genérica).
    """
    words = [w for w in re.split(r"[\s,.()/]+", _APOSTROPHES.sub("", name or "").upper()) if w]
    core = [w for w in words if w not in _SUFFIXES and w != "&"]
    out: list[str] = []
    if core:
        out.append(" ".join(core))
        first = core[0]
        if len(core) > 1 and len(first) >= 4 and first.isalpha() and first not in _GENERIC:
            out.append(first)
    for alias in extra:
        clean = _APOSTROPHES.sub("", alias).upper().strip()
        if clean and clean not in out:
            out.append(clean)
    return out


class Matcher:
    """Decide si un titular menciona a la empresa: su ticker o alguno de sus nombres."""

    def __init__(self, symbol: str, aliases: Sequence[str]) -> None:
        self.symbol = symbol
        self.aliases = tuple(aliases)
        parts = [
            # Las palabras del nombre admiten espacio, guion o nada entre ellas ("Coca-Cola",
            # "ExxonMobil") y una "s" final (el posesivo sin apóstrofo: "Nvidias").
            r"\b" + r"[\s\-]*".join(re.escape(w) for w in alias.split()) + r"s?\b"
            for alias in self.aliases
        ]
        self._name = re.compile("|".join(parts), re.IGNORECASE) if parts else None
        # El ticker distingue mayúsculas ("ON" no es "on"); con una sola letra no se busca.
        self._ticker = (
            re.compile(rf"(?<![A-Za-z0-9]){re.escape(symbol)}(?![A-Za-z0-9])")
            if len(symbol) > 1
            else None
        )

    def mentions(self, headline: str) -> bool:
        if self._ticker is not None and self._ticker.search(headline):
            return True
        return (
            self._name is not None and self._name.search(_APOSTROPHES.sub("", headline)) is not None
        )

    @property
    def names(self) -> list[str]:
        """Lo que se busca, para explicarlo en la interfaz."""
        return list(dict.fromkeys([self.symbol, *self.aliases]))


# --- Resumen -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Scored:
    """Un titular calificado (o sin calificar: `label` None)."""

    published_at: datetime
    label: Label | None
    score: float | None
    mentions: bool


@dataclass(frozen=True)
class Tally:
    count: int
    positive: int
    neutral: int
    negative: int
    average: float | None  # N/A con menos de MIN_NEWS


def tally(items: Sequence[Scored], min_news: int = MIN_NEWS) -> Tally:
    """Conteo por tono y puntaje promedio de los titulares calificados que mencionan a la
    empresa."""
    rated = [i for i in items if i.mentions and i.label is not None and i.score is not None]
    scores = [i.score for i in rated if i.score is not None]
    return Tally(
        count=len(rated),
        positive=sum(i.label == "positiva" for i in rated),
        neutral=sum(i.label == "neutral" for i in rated),
        negative=sum(i.label == "negativa" for i in rated),
        average=sum(scores) / len(scores) if len(scores) >= min_news else None,
    )


def market_day(moment: datetime) -> date:
    return moment.astimezone(MARKET_TZ).date()


def window(items: Sequence[Scored], last_day: date, days: int) -> Tally:
    """Los `days` días que terminan en `last_day` (incluido), en hora del mercado."""
    first = last_day - timedelta(days=days - 1)
    return tally([i for i in items if first <= market_day(i.published_at) <= last_day])


def by_day(items: Sequence[Scored], last_day: date, days: int) -> list[tuple[date, Tally]]:
    """Un renglón por día (también los días sin noticias), del más antiguo al más reciente.

    El promedio de un día existe desde 1 titular: la gráfica muestra cuántos hay."""
    grouped: dict[date, list[Scored]] = {}
    for item in items:
        grouped.setdefault(market_day(item.published_at), []).append(item)
    first = last_day - timedelta(days=days - 1)
    return [
        (day, tally(grouped.get(day, []), min_news=1))
        for day in (first + timedelta(days=n) for n in range(days))
    ]
