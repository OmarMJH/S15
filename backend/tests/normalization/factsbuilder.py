"""Constructor de `companyfacts` sintéticos para las pruebas de normalización."""

from collections import defaultdict
from datetime import date, timedelta
from itertools import count
from typing import Any

from app.providers.schemas import CompanyFacts

_accn = count(1)


class Facts:
    def __init__(self) -> None:
        self.data: dict[str, dict[str, dict[str, list[dict[str, Any]]]]] = defaultdict(
            lambda: defaultdict(lambda: defaultdict(list))
        )

    def add(
        self,
        tag: str,
        end: date,
        val: float,
        *,
        start: date | None = None,
        form: str = "10-Q",
        filed: date | None = None,
        unit: str = "USD",
        fy: int | None = None,
        fp: str | None = None,
        taxonomy: str = "us-gaap",
    ) -> "Facts":
        filed = filed or end + timedelta(days=35)
        self.data[taxonomy][tag][unit].append(
            {
                "start": start.isoformat() if start else None,
                "end": end.isoformat(),
                "val": val,
                "accn": f"0000000000-{filed:%y}-{next(_accn):06d}",
                "fy": fy if fy is not None else filed.year,
                "fp": fp,
                "form": form,
                "filed": filed.isoformat(),
            }
        )
        return self

    def quarters(
        self,
        tag: str,
        year_start: date,
        ends: list[date],
        values: list[float],
        *,
        unit: str = "USD",
    ) -> "Facts":
        """Trimestres de 3 meses (10-Q), encadenados desde el inicio del año fiscal."""
        start = year_start
        for end, val in zip(ends, values, strict=True):
            self.add(tag, end, val, start=start, unit=unit)
            start = end + timedelta(days=1)
        return self

    def ytd(
        self,
        tag: str,
        year_start: date,
        ends: list[date],
        cumulative: list[float],
        *,
        unit: str = "USD",
    ) -> "Facts":
        """Acumulados del año (3, 6, 9 meses en 10-Q; 12 meses en 10-K)."""
        for i, (end, val) in enumerate(zip(ends, cumulative, strict=True)):
            self.add(tag, end, val, start=year_start, form="10-K" if i == 3 else "10-Q", unit=unit)
        return self

    def instants(self, tag: str, ends: list[date], values: list[float]) -> "Facts":
        for i, (end, val) in enumerate(zip(ends, values, strict=True)):
            self.add(tag, end, val, form="10-K" if i % 4 == 3 else "10-Q")
        return self

    def build(self) -> CompanyFacts:
        return CompanyFacts.model_validate(
            {"cik": 1, "entity_name": "Demo", "facts": {k: dict(v) for k, v in self.data.items()}}
        )
