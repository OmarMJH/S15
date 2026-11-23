"""Controles de calidad de los datos cargados (PLAN.md 5.6).

Cada control devuelve `Issue`s; el servicio que carga los datos los guarda en `data_issues`.
Los controles nunca detienen la carga: solo dejan constancia para la vista Estado de datos.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise
from typing import Any

from app.providers.schemas import PriceBar

MAX_EXAMPLES = 20  # fechas de ejemplo por control, para no inflar el JSON
JUMP_THRESHOLD = 0.5


@dataclass(frozen=True)
class Issue:
    check: str
    details: dict[str, Any] = field(default_factory=dict)


def _issue(check: str, days: Sequence[date], **extra: Any) -> Issue:
    return Issue(
        check,
        {"count": len(days), "dates": [d.isoformat() for d in days[:MAX_EXAMPLES]], **extra},
    )


def check_prices(
    bars: Sequence[PriceBar],
    split_dates: Iterable[date] = (),
    *,
    expected_days: Callable[[date, date], list[date]] | None = None,
) -> list[Issue]:
    """OHLC coherente, precios > 0, volumen ≥ 0, saltos > 50 % sin split y días faltantes."""
    if not bars:
        return []
    ordered = sorted(bars, key=lambda b: b.date)
    splits = set(split_dates)
    issues: list[Issue] = []

    inconsistent = [
        b.date
        for b in ordered
        if b.open is not None
        and b.high is not None
        and b.low is not None
        and (
            b.high < max(b.open, b.close) * (1 - 1e-6) or b.low > min(b.open, b.close) * (1 + 1e-6)
        )
    ]
    if inconsistent:
        issues.append(_issue("ohlc_inconsistente", inconsistent))

    non_positive = [
        b.date for b in ordered if any(v is not None and v <= 0 for v in (b.open, b.high, b.low))
    ]
    if non_positive:
        issues.append(_issue("precio_no_positivo", non_positive))

    negative_volume = [b.date for b in ordered if b.volume is not None and b.volume < 0]
    if negative_volume:
        issues.append(_issue("volumen_negativo", negative_volume))

    jumps = [
        cur.date
        for prev, cur in pairwise(ordered)
        if abs(cur.close / prev.close - 1) > JUMP_THRESHOLD and cur.date not in splits
    ]
    if jumps:
        issues.append(_issue("salto_sin_split", jumps, threshold=JUMP_THRESHOLD))

    if expected_days is not None:
        have = {b.date for b in ordered}
        missing = [d for d in expected_days(ordered[0].date, ordered[-1].date) if d not in have]
        if missing:
            issues.append(_issue("dias_faltantes", missing))
    return issues
