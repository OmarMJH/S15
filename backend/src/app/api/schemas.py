"""Modelos de respuesta de la API (documentados en OpenAPI; el frontend genera sus tipos)."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.api.labels import Format

Signal = Literal["alcista", "bajista", "neutral"]
PriceRange = Literal["1M", "6M", "YTD", "1A", "5A", "MAX"]
Interval = Literal["D", "W", "M"]
PeriodKind = Literal["annual", "quarterly", "ttm"]


class MetricOut(BaseModel):
    value: float | None
    na_reason: str | None = None


class SourceInfo(BaseModel):
    dataset: str
    source: str | None
    as_of: datetime | None = Field(description="Última actualización exitosa")
    detail: str | None = None


# --- Búsqueda ----------------------------------------------------------------------------


class SearchResult(BaseModel):
    ticker: str
    name: str | None
    exchange: str | None
    cik: int | None


class SearchOut(BaseModel):
    results: list[SearchResult]
    warning: str | None = None


# --- Resumen -----------------------------------------------------------------------------


class PriceInfo(BaseModel):
    last: float
    date: date
    change: float | None
    change_pct: float | None
    currency: str


class Range52wOut(BaseModel):
    high: float | None
    low: float | None
    pct_from_high: float | None
    pct_from_low: float | None


class SignalOut(BaseModel):
    indicator: str
    value: float | None
    signal: Signal
    note: str


class SignalSummary(BaseModel):
    rows: list[SignalOut]
    counts: dict[Signal, int]


class CompanySummary(BaseModel):
    ticker: str
    name: str | None
    type: Literal["stock", "etf"]
    exchange: str | None
    cik: int | None
    sic: str | None
    sic_description: str | None
    filer_type: str | None
    fiscal_year_end: str | None
    website: str | None
    price: PriceInfo | None
    range_52w: Range52wOut | None
    kpis: dict[str, MetricOut]
    signals: SignalSummary
    fundamentals_available: bool
    fundamentals_note: str | None
    sources: list[SourceInfo]
    warnings: list[str]


# --- Precios e indicadores ---------------------------------------------------------------


class Bar(BaseModel):
    date: date
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: float | None


class PriceSeriesOut(BaseModel):
    ticker: str
    range: PriceRange
    interval: Interval
    adjusted: bool = Field(description="OHLC ajustado por splits y dividendos")
    bars: list[Bar]
    indicators: dict[str, list[float | None]] = Field(
        description="Series alineadas con `bars`; null durante el calentamiento"
    )
    signals: SignalSummary
    sources: list[SourceInfo]
    warnings: list[str]


# --- Estados financieros -----------------------------------------------------------------


class PeriodOut(BaseModel):
    label: str
    period_end: date
    period_start: date | None
    fiscal_year: int
    fiscal_quarter: int | None
    filed: date | None


class StatementRow(BaseModel):
    concept: str
    label: str
    format: Format
    values: list[float | None]
    derived: list[bool]


class Statement(BaseModel):
    key: Literal["income", "balance", "cashflow"]
    label: str
    rows: list[StatementRow]


class FinancialsOut(BaseModel):
    ticker: str
    period: PeriodKind
    available: bool
    note: str | None
    periods: list[PeriodOut]
    statements: list[Statement]
    sources: list[SourceInfo]
    warnings: list[str]


# --- Ratios ------------------------------------------------------------------------------


class HistoryPoint(BaseModel):
    period_end: date
    value: float | None


class RatioOut(BaseModel):
    key: str
    label: str
    format: Format
    value: float | None
    na_reason: str | None
    percentile: float | None = Field(description="Percentil (0–100) contra su propia historia")
    history: list[HistoryPoint]


class RatioGroupOut(BaseModel):
    key: str
    label: str
    metrics: list[RatioOut]


class RatiosOut(BaseModel):
    ticker: str
    available: bool
    note: str | None
    period_end: date | None = Field(description="Cierre del último TTM usado")
    price_date: date | None
    financial_company: bool
    groups: list[RatioGroupOut]
    sources: list[SourceInfo]
    warnings: list[str]


# --- Scores de calidad -------------------------------------------------------------------

Zone = Literal["segura", "gris", "peligro"]


class CriterionOut(BaseModel):
    key: str
    label: str
    group: Literal["rentabilidad", "apalancamiento", "eficiencia"]
    passed: bool | None = Field(description="null: no se pudo evaluar")
    current: float | None
    previous: float | None
    format: Format
    note: str | None


class ScorePoint(BaseModel):
    fiscal_year: int
    period_end: date
    value: float | None
    zone: Zone | None = None


class PiotroskiOut(BaseModel):
    fiscal_year: int
    period_end: date
    score: int | None
    evaluated: int = Field(description="Criterios que se pudieron evaluar (de 9)")
    na_reason: str | None
    criteria: list[CriterionOut]
    history: list[ScorePoint]


class AltmanComponentOut(BaseModel):
    key: str
    label: str
    weight: float
    value: float | None


class AltmanOut(BaseModel):
    model: Literal["Z", "Z''"]
    label: str
    value: float | None
    zone: Zone | None
    na_reason: str | None
    period_end: date | None = Field(description="Cierre del último TTM usado")
    price_date: date | None
    safe_above: float = Field(description="Arriba de este valor: zona segura")
    distress_below: float = Field(description="Abajo de este valor: zona de peligro")
    components: list[AltmanComponentOut]
    history: list[ScorePoint] = Field(description="Por año fiscal, al precio del cierre del año")


class ScoresOut(BaseModel):
    ticker: str
    available: bool
    note: str | None
    financial_company: bool
    piotroski: PiotroskiOut | None
    altman: AltmanOut | None
    sources: list[SourceInfo]
    warnings: list[str]


# --- Riesgo ------------------------------------------------------------------------------


class DrawdownOut(BaseModel):
    value: float
    peak: date
    trough: date
    recovery: date | None
    duration_days: int
    recovery_days: int | None


class HistogramBin(BaseModel):
    start: float
    end: float
    count: int


class CumulativeOut(BaseModel):
    dates: list[date]
    ticker: list[float | None]
    benchmark: list[float | None]


class SeriesOut(BaseModel):
    dates: list[date]
    values: list[float | None]


class RollingOut(BaseModel):
    dates: list[date]
    volatility_63: list[float | None]
    volatility_252: list[float | None]
    beta_252: list[float | None]
    sharpe_252: list[float | None]


class MonthlyRow(BaseModel):
    year: int
    months: list[float | None] = Field(min_length=12, max_length=12)


class PeriodReturns(BaseModel):
    price: dict[str, float | None]
    total: dict[str, float | None]
    benchmark: dict[str, float | None]


class RiskOut(BaseModel):
    ticker: str
    benchmark: str
    as_of: date
    window_years: int
    kpis: dict[str, MetricOut]
    max_drawdown: DrawdownOut | None
    period_returns: PeriodReturns
    cumulative: CumulativeOut
    drawdown: SeriesOut
    histogram: list[HistogramBin]
    var_95: float | None
    rolling: RollingOut
    monthly: list[MonthlyRow]
    risk_free_note: str | None
    sources: list[SourceInfo]
    warnings: list[str]


# --- Estado de datos ---------------------------------------------------------------------


class ProviderStatus(BaseModel):
    name: str
    configured: bool
    note: str | None
    limit: str
    calls_24h: int
    errors_24h: int
    last_call_at: datetime | None


class DatasetStatus(BaseModel):
    ticker: str | None
    dataset: str
    last_success_at: datetime | None
    last_attempt_at: datetime | None
    last_error: str | None
    source: str | None


class IssueOut(BaseModel):
    id: int
    ticker: str | None
    dataset: str
    check: str
    details: dict[str, object]
    detected_at: datetime


class DataStatusOut(BaseModel):
    providers: list[ProviderStatus]
    datasets: list[DatasetStatus]
    issues: list[IssueOut]


# --- Lista de interés --------------------------------------------------------------------


class TagOut(BaseModel):
    id: int
    name: str
    color: int = Field(ge=1, le=6, description="Posición en la paleta categórica (1–6)")
    count: int = Field(default=0, description="Tickers de la lista con esta etiqueta")


class TagIn(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    color: int | None = Field(default=None, ge=1, le=6, description="Sin color: el siguiente libre")


class TagPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=32)
    color: int | None = Field(default=None, ge=1, le=6)


class WatchlistItemOut(BaseModel):
    ticker: str
    name: str | None
    type: Literal["stock", "etf"]
    exchange: str | None
    sector: str | None = Field(description="Aproximado a partir del SIC de la SEC")
    industry: str | None = Field(description="Descripción del SIC")
    notes: str | None
    added_at: datetime
    tags: list[int]
    as_of: date | None = Field(description="Fecha del precio del snapshot; null si aún no hay")
    altman_zone: Literal["segura", "gris", "peligro"] | None = Field(
        default=None, description="Zona de la Z de Altman actual"
    )
    fundamentals_period_end: date | None = Field(description="Cierre del último TTM usado")
    values: dict[str, float | None] = Field(description="Último valor de cada métrica")
    flags: dict[str, bool | None] = Field(description="Señales sí/no (precio > SMA 200…)")
    na: dict[str, str] = Field(description="Motivo de cada valor N/A")
    spark: list[float] = Field(description="Cierres semanales del último año")


class WatchlistOut(BaseModel):
    items: list[WatchlistItemOut]
    tags: list[TagOut]


class WatchlistAdd(BaseModel):
    ticker: str = Field(min_length=1, max_length=16)
    notes: str | None = Field(default=None, max_length=2000)
    tags: list[int] = []


class WatchlistPatch(BaseModel):
    notes: str | None = Field(default=None, max_length=2000, description="null o vacío: borra")
    tags: list[int] | None = Field(default=None, description="Reemplaza las etiquetas")


class FieldOut(BaseModel):
    key: str
    label: str
    format: Format


class FieldGroupOut(BaseModel):
    key: str
    label: str
    fields: list[FieldOut]


class FlagOut(BaseModel):
    key: str
    label: str


class RangeFilter(BaseModel):
    """Valor entre `min` y `max` (inclusive). Un valor N/A no cumple."""

    kind: Literal["range"] = "range"
    field: str
    min: float | None = None
    max: float | None = None


class FlagFilter(BaseModel):
    """Señal sí/no que debe cumplirse (ej. precio > SMA 200)."""

    kind: Literal["flag"] = "flag"
    field: str


class InFilter(BaseModel):
    """Sector, zona de Altman o etiqueta (id) dentro de la lista de valores."""

    kind: Literal["in"] = "in"
    field: Literal["sector", "altman_zone", "tags"]
    values: list[str] = Field(min_length=1)


ScreenFilter = Annotated[RangeFilter | FlagFilter | InFilter, Field(discriminator="kind")]


class ScreenSort(BaseModel):
    field: str
    desc: bool = False


class ScreenDefinition(BaseModel):
    filters: list[ScreenFilter] = []
    columns: list[str] = Field(default=[], description="Campos visibles, en orden")
    sort: ScreenSort | None = None


class PresetOut(ScreenDefinition):
    key: str
    name: str
    description: str


class SavedScreenIn(ScreenDefinition):
    name: str = Field(min_length=1, max_length=64)


class SavedScreenOut(SavedScreenIn):
    id: int
    created_at: datetime
    updated_at: datetime


class ScreenerMetaOut(BaseModel):
    groups: list[FieldGroupOut] = Field(description="Métricas del snapshot por grupo")
    flags: list[FlagOut] = Field(description="Señales sí/no del snapshot")
    presets: list[PresetOut]


# --- Jobs y "Actualizar ahora" -----------------------------------------------------------

RunStatus = Literal["running", "success", "partial", "error", "interrupted"]


class JobRunOut(BaseModel):
    job: str
    label: str
    scheduled_for: datetime
    started_at: datetime
    finished_at: datetime | None
    status: RunStatus
    stats: dict[str, int]
    error: str | None


class RefreshRequestOut(BaseModel):
    id: int
    requested_at: datetime
    picked_at: datetime | None
    done_at: datetime | None
    state: Literal["queued", "running", "done"]
    runs: list[JobRunOut]


class JobScheduleOut(BaseModel):
    job: str
    label: str
    schedule: str
    manual: bool = Field(description="Lo incluye «Actualizar ahora»")
    last_run: JobRunOut | None


class JobsOut(BaseModel):
    request: RefreshRequestOut | None = Field(description="Última solicitud manual")
    jobs: list[JobScheduleOut]


# --- Glosario ----------------------------------------------------------------------------


class GlossaryEntryOut(BaseModel):
    id: str = Field(description="Ancla de la entrada en /glosario")
    term: str
    aliases: list[str] = []
    summary: str
    formula: str | None = None
    details: str | None = None
    reading: str | None = None
    na: list[str] = Field(default=[], description="Cuándo sale N/A")
    keys: list[str] = Field(default=[], description="Claves de la API que describe")
    xbrl_tags: list[str] = Field(default=[], description="Tags XBRL en orden de prioridad")
    xbrl_sum_of: list[str] = Field(
        default=[], description="Respaldo: suma de estos tags si no hay ninguno de `xbrl_tags`"
    )


class GlossarySectionOut(BaseModel):
    key: str
    label: str
    intro: str | None = None
    where: list[str] = Field(description="Pestañas donde aparecen estas métricas")
    entries: list[GlossaryEntryOut]


class GlossaryOut(BaseModel):
    sections: list[GlossarySectionOut]
