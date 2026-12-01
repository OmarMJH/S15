"""Esquemas internos a los que cada adaptador convierte las respuestas (PLAN.md 2.4)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True)


# --- Precios -----------------------------------------------------------------------------


class PriceBar(_Model):
    date: date
    open: float | None
    high: float | None
    low: float | None
    close: float = Field(gt=0)  # ajustado por splits
    adj_close: float = Field(gt=0)  # ajustado por splits y dividendos
    volume: int | None


class CorporateActionIn(_Model):
    date: date
    type: Literal["dividend", "split"]
    value: float = Field(gt=0)  # monto del dividendo o factor del split (ej. 4.0 para 4:1)


class PriceHistory(_Model):
    symbol: str
    bars: list[PriceBar]
    actions: list[CorporateActionIn] = []
    # Tipo que reporta el proveedor (`None` si no lo dice): corrige la clasificación inicial.
    instrument_type: Literal["stock", "etf"] | None = None
    name: str | None = None


# --- SEC ---------------------------------------------------------------------------------


class TickerEntry(_Model):
    ticker: str
    cik: int
    name: str
    exchange: str | None = None


class FilingRef(_Model):
    accession: str
    form: str
    filing_date: date
    report_date: date | None


class CompanySubmissions(_Model):
    cik: int
    name: str
    tickers: list[str]
    exchanges: list[str]
    sic: str | None
    sic_description: str | None
    fiscal_year_end: str | None  # MMDD
    website: str | None
    filings: list[FilingRef]

    @property
    def filer_type(self) -> str | None:
        """10-K para emisores domésticos; 20-F / 40-F para extranjeros (PLAN.md 3.9)."""
        forms = {f.form.removesuffix("/A") for f in self.filings}
        for form in ("10-K", "10-Q", "20-F", "40-F"):
            if form in forms:
                return "10-K" if form == "10-Q" else form
        return None

    def latest_periodic_filing(self) -> FilingRef | None:
        periodic = {"10-K", "10-Q", "10-K/A", "10-Q/A"}
        candidates = [f for f in self.filings if f.form in periodic]
        return max(candidates, key=lambda f: f.filing_date, default=None)


class XbrlFactIn(_Model):
    """Un hecho de `companyfacts`. `fy`/`fp` son del filing, no del periodo (PLAN.md 3.5)."""

    start: date | None = None
    end: date
    val: float
    accn: str
    fy: int | None = None
    fp: str | None = None
    form: str
    filed: date
    frame: str | None = None


class CompanyFacts(_Model):
    cik: int
    entity_name: str
    # taxonomía → tag → unidad → hechos
    facts: dict[str, dict[str, dict[str, list[XbrlFactIn]]]]


# --- Macro -------------------------------------------------------------------------------


class MacroObservationIn(_Model):
    date: date
    value: float


class MacroSeriesData(_Model):
    series_id: str
    title: str | None = None
    units: str | None = None
    frequency: str | None = None
    observations: list[MacroObservationIn]
