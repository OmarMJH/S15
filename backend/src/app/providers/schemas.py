"""Esquemas internos a los que cada adaptador convierte las respuestas (PLAN.md 2.4)."""

from datetime import date, datetime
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


class QuoteIn(_Model):
    """Cotización de la sesión en curso (o de la última, si el mercado está cerrado)."""

    symbol: str
    price: float = Field(gt=0)
    quote_at: datetime  # hora de la última operación, con zona horaria
    open: float | None = None
    high: float | None = None
    low: float | None = None
    volume: int | None = None  # acumulado del día


class IntradayBarIn(_Model):
    """Barra de 15 minutos de la sesión regular; `ts` es su inicio, con zona horaria."""

    ts: datetime
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float = Field(gt=0)  # sin ajustar; la última puede estar en curso
    volume: int | None = None


class IntradayIn(_Model):
    """Una consulta intradía: la cotización y las barras de las últimas sesiones."""

    symbol: str
    quote: QuoteIn
    bars: list[IntradayBarIn]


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


# --- Perfil, pares, analistas y eventos (Finnhub y yfinance) -----------------------------


class ProfileIn(_Model):
    """Perfil del proveedor. `industry` es la clasificación del proveedor (Finnhub, en inglés)."""

    name: str | None = None
    industry: str | None = None
    country: str | None = None
    ipo: date | None = None
    website: str | None = None


class RecommendationIn(_Model):
    period: date  # primer día del mes
    strong_buy: int
    buy: int
    hold: int
    sell: int
    strong_sell: int


class EarningsSurpriseIn(_Model):
    period_end: date
    fiscal_year: int | None = None
    fiscal_quarter: int | None = None
    eps_actual: float | None
    eps_estimate: float | None
    surprise_pct: float | None


class EarningsEventIn(_Model):
    """Fecha de reporte (pasada o próxima) con los estimados del consenso."""

    date: date
    hour: str | None = None  # bmo (antes de abrir), amc (después de cerrar) o vacío
    fiscal_year: int | None = None
    fiscal_quarter: int | None = None
    eps_estimate: float | None = None
    eps_actual: float | None = None
    revenue_estimate: float | None = None
    revenue_actual: float | None = None


class InsiderTransactionIn(_Model):
    id: str
    name: str
    filing_date: date
    transaction_date: date | None
    code: str  # código del Formulario 4 (P compra, S venta, M ejercicio, G regalo…)
    shares: float  # cambio en acciones (negativo = disminuye su tenencia)
    price: float | None
    shares_after: float | None
    derivative: bool = False


class NewsIn(_Model):
    url: str
    published_at: datetime
    headline: str
    summary: str | None = None
    publisher: str | None = None


class PriceTargetIn(_Model):
    low: float | None
    mean: float | None
    median: float | None
    high: float | None
    analysts: int | None


class ShortInterestIn(_Model):
    settlement_date: date
    short_shares: float | None
    pct_float: float | None  # fracción (0.0099 = 0.99 %)
    days_to_cover: float | None


class QuoteInfoIn(_Model):
    """Lo que sale de una sola consulta de `info` en yfinance."""

    price_target: PriceTargetIn | None = None
    short_interest: list[ShortInterestIn] = []  # el último dato y el del mes anterior
    ex_dividend: date | None = None
    dividend_payment: date | None = None
    last_dividend: float | None = None


EstimatePeriod = Literal["0q", "+1q", "0y", "+1y"]


class EstimateIn(_Model):
    period: EstimatePeriod
    eps_avg: float | None = None
    eps_low: float | None = None
    eps_high: float | None = None
    eps_year_ago: float | None = None
    eps_growth: float | None = None
    eps_analysts: int | None = None
    revenue_avg: float | None = None
    revenue_low: float | None = None
    revenue_high: float | None = None
    revenue_growth: float | None = None
    revenue_analysts: int | None = None
    # EPS promedio hoy y hace 7, 30, 60 y 90 días; revisiones al alza/baja en 7 y 30 días.
    trend: dict[str, float | None] = {}
    revisions: dict[str, int | None] = {}


class HolderIn(_Model):
    holder: str
    report_date: date
    shares: float | None
    value: float | None
    pct_held: float | None
    pct_change: float | None


class RosterIn(_Model):
    name: str
    position: str | None
    shares: float | None = None


class OwnershipIn(_Model):
    insiders_pct: float | None = None
    institutions_pct: float | None = None
    institutions_float_pct: float | None = None
    institutions_count: int | None = None
    holders: list[HolderIn] = []
    roster: list[RosterIn] = []
