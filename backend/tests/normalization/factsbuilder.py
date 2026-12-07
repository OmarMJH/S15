"""Constructor de `companyfacts` sintéticos para las pruebas de normalización."""

import gzip
import json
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
        self._accessions: dict[tuple[date, str], str] = {}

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
        accn: str | None = None,
    ) -> "Facts":
        filed = filed or end + timedelta(days=35)
        self.data[taxonomy][tag][unit].append(
            {
                "start": start.isoformat() if start else None,
                "end": end.isoformat(),
                "val": val,
                # Mismo filing (fecha y forma) → mismo número, como en la SEC.
                "accn": accn or self._accession(filed, form),
                "fy": fy if fy is not None else filed.year,
                "fp": fp,
                "form": form,
                "filed": filed.isoformat(),
            }
        )
        return self

    def _accession(self, filed: date, form: str) -> str:
        key = (filed, form)
        if key not in self._accessions:
            self._accessions[key] = f"0000000000-{filed:%y}-{next(_accn):06d}"
        return self._accessions[key]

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

    def build(self, cik: int = 1) -> CompanyFacts:
        return CompanyFacts.model_validate(
            {"cik": cik, "entity_name": "Demo", "facts": {k: dict(v) for k, v in self.data.items()}}
        )


def sec_payload(facts: CompanyFacts) -> bytes:
    """`companyfacts` con el formato de la SEC, comprimido como en `raw_responses`."""
    body = {
        "cik": facts.cik,
        "entityName": facts.entity_name,
        "facts": {
            taxonomy: {
                tag: {
                    "units": {
                        unit: [f.model_dump(mode="json") for f in items]
                        for unit, items in units.items()
                    }
                }
                for tag, units in tags.items()
            }
            for taxonomy, tags in facts.facts.items()
        },
    }
    return gzip.compress(json.dumps(body).encode())
