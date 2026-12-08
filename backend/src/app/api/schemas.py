"""Modelos de respuesta de la API (documentados en OpenAPI; el frontend genera sus tipos)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.api.labels import Format

Signal = Literal["alcista", "bajista", "neutral"]
PriceRange = Literal["1D", "1S", "1M", "6M", "YTD", "1A", "5A", "MAX"]
Interval = Literal["D", "W", "M"]
IntradayRange = Literal["1D", "1S"]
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
    industry: str | None = Field(description="Industria del proveedor (Finnhub), en español")
    sector: str | None = Field(description="Uno de los 11 sectores SPDR (industria o SIC)")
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
    time: datetime | None = Field(
        default=None, description="Inicio de la barra de 15 min (1D y 1S); null en barras diarias"
    )
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: float | None


class LevelOut(BaseModel):
    price: float
    kind: Literal["soporte", "resistencia"]
    touches: int = Field(description="Pivotes en la zona")
    last_touch: date


class FibLevelOut(BaseModel):
    ratio: float
    price: float


class FibonacciOut(BaseModel):
    high: float
    high_date: date
    low: float
    low_date: date
    trend: Literal["alcista", "bajista"]
    levels: list[FibLevelOut]


class PriceSeriesOut(BaseModel):
    ticker: str
    range: PriceRange
    interval: Interval
    adjusted: bool = Field(description="OHLC ajustado por splits y dividendos")
    bar_minutes: int | None = Field(
        default=None,
        description="15 en 1D y 1S (barras intradía sin ajustar; se ignora `interval`); null si no",
    )
    bars: list[Bar]
    indicators: dict[str, list[float | None]] = Field(
        description="Series alineadas con `bars`; null durante el calentamiento"
    )
    levels: list[LevelOut] = Field(
        description="Soportes y resistencias del rango visible (indicador `sr`)"
    )
    fibonacci: FibonacciOut | None = Field(description="Retrocesos del rango (`fibonacci`)")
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


class BeneishIndexOut(BaseModel):
    key: str
    label: str
    weight: float = Field(description="Coeficiente del modelo")
    value: float | None = Field(description="Valor que entra al modelo (1 si se sustituyó)")
    contribution: float | None = Field(description="Coeficiente × valor")
    neutral: bool = Field(description="Sin datos: se usó 1 (sin cambio contra el año anterior)")
    note: str | None
    typical: float = Field(description="Promedio de las empresas no manipuladoras (Beneish 1999)")
    manipulators: float = Field(description="Promedio de las manipuladoras (Beneish 1999)")


class BeneishOut(BaseModel):
    fiscal_year: int
    period_end: date
    value: float | None
    flagged: bool | None = Field(description="M mayor que el umbral: posible manipulación")
    threshold: float
    na_reason: str | None
    indices: list[BeneishIndexOut]
    history: list[ScorePoint]


class ScoresOut(BaseModel):
    ticker: str
    available: bool
    note: str | None
    financial_company: bool
    piotroski: PiotroskiOut | None
    altman: AltmanOut | None
    beneish: BeneishOut | None
    sources: list[SourceInfo]
    warnings: list[str]


# --- Valoración --------------------------------------------------------------------------


class DcfInput(BaseModel):
    """Supuestos editables de la valoración (tasas en fracción: 0.08 = 8 %)."""

    fcf_base_kind: Literal["ttm", "avg3"] = Field(
        default="ttm", description="FCF base: últimos 12 meses o promedio de 3 años fiscales"
    )
    growth_high: float = Field(ge=-0.5, le=1.0, description="Crecimiento anual de la etapa 1")
    years_high: int = Field(ge=0, le=15)
    years_fade: int = Field(ge=0, le=15, description="Años de convergencia al terminal")
    terminal_growth: float = Field(ge=-0.02, le=0.06)
    risk_free: float = Field(ge=0, le=0.2)
    beta: float = Field(ge=-1, le=5)
    equity_risk_premium: float = Field(ge=0, le=0.2)
    cost_of_debt: float = Field(ge=0, le=0.3)
    tax_rate: float = Field(ge=0, le=0.6)
    ddm_growth: float = Field(ge=-0.05, le=0.15)
    wacc_override: float | None = Field(
        default=None, ge=0.01, le=0.3, description="WACC manual; null = calculado"
    )


class ProjectionOut(BaseModel):
    year: int
    growth: float
    fcf: float
    discount_factor: float
    present_value: float


class SensitivityOut(BaseModel):
    waccs: list[float]
    growths: list[float]
    values: list[list[float | None]] = Field(description="Valor por acción: fila WACC, columna g")


class RangeOut(BaseModel):
    key: str
    label: str
    low: float
    high: float


class DcfOut(BaseModel):
    price: float
    fcf_base: float | None
    cost_of_equity: float
    wacc: float
    equity_weight: float = Field(description="E / (D + E) a valor de mercado")
    per_share: MetricOut
    upside: float | None = Field(description="Valor / precio − 1")
    margin_of_safety: float | None = Field(description="(Valor − precio) / valor")
    enterprise_value: float | None
    equity_value: float | None
    terminal_value: float | None
    pv_terminal: float | None
    terminal_share: float | None = Field(description="Parte del EV que aporta el valor terminal")
    projection: list[ProjectionOut]
    sensitivity: SensitivityOut
    implied_growth: MetricOut = Field(description="DCF inverso: crecimiento implícito en el precio")
    ddm: MetricOut
    ranges: list[RangeOut] = Field(description="Rangos del DCF y el DDM para el football field")


class MultipleOut(BaseModel):
    key: str
    label: str
    current: float | None
    mean_5y: float | None
    median_5y: float | None
    mean_10y: float | None
    median_10y: float | None
    points_10y: int
    implied_price: float | None = Field(description="Precio si volviera a la mediana")


class ComparableOut(BaseModel):
    key: str
    label: str
    current: float | None
    peers: int = Field(description="Pares con múltiplo positivo")
    median: float | None
    p25: float | None
    p75: float | None
    implied_price: float | None = Field(description="Precio si cotizara a la mediana de sus pares")
    implied_low: float | None
    implied_high: float | None


class GrahamOut(BaseModel):
    value: MetricOut
    eps: float | None
    bvps: float | None


class FcfPoint(BaseModel):
    fiscal_year: int
    period_end: date
    value: float | None


class ValuationOut(BaseModel):
    ticker: str
    available: bool
    note: str | None
    financial_company: bool
    price: float | None
    price_date: date | None
    period_end: date | None = Field(description="Cierre del último TTM usado")
    shares: float | None
    net_debt: float | None
    total_debt: float | None
    market_cap: float | None
    fcf_ttm: float | None
    fcf_avg3: float | None
    defaults: DcfInput | None
    notes: dict[str, str] = Field(description="Origen de cada supuesto precargado")
    dcf: DcfOut | None
    multiples: list[MultipleOut]
    comparables: list[ComparableOut]
    comparables_peers: list[str] = Field(
        description="Pares con datos en caché usados en los comparables"
    )
    comparables_note: str | None
    graham: GrahamOut | None
    ranges: list[RangeOut] = Field(
        description="Múltiplos históricos y de pares (p25–p75), Graham y 52 semanas"
    )
    fcf_history: list[FcfPoint]
    sources: list[SourceInfo]
    warnings: list[str]


class ScenarioIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    assumptions: DcfInput


class ScenarioOut(ScenarioIn):
    id: int
    created_at: datetime
    price: float = Field(description="Precio al guardar el escenario")
    per_share: float | None
    upside: float | None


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
    quote_at: datetime | None = Field(
        default=None,
        description="Hora de la cotización intradía usada como precio; null si es el cierre",
    )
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


class MarketSessionOut(BaseModel):
    day: date
    open: datetime
    close: datetime


class IntradaySeriesOut(BaseModel):
    ticker: str
    reference: float | None = Field(description="Último cierre antes del rango: base del cambio")
    prices: list[float | None] = Field(
        description="Cierre de cada barra de 15 min, alineado con `slots`; null si no hay"
    )
    last: float | None = Field(
        description="Precio vigente de la lista si es de la última sesión; si no, última barra"
    )
    change: float | None = Field(description="`last` contra `reference`")


class WatchlistIntradayOut(BaseModel):
    range: IntradayRange
    bar_minutes: int
    sessions: list[MarketSessionOut] = Field(
        description="Sesiones del rango (vacío si todavía no hay barras)"
    )
    slots: list[datetime] = Field(description="Inicio de cada barra de 15 min del rango, en UTC")
    series: list[IntradaySeriesOut]
    base_day: date | None = Field(description="Fecha del cierre contra el que se mide el cambio")
    updated_at: datetime | None = Field(description="Última descarga de barras del rango")
    live: bool = Field(description="La última sesión del rango sigue abierta")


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


class QuoteSettingsOut(BaseModel):
    interval_minutes: int = Field(
        description="Minutos entre cotizaciones de la lista con el mercado abierto; 0 = solo cierre"
    )
    options: list[int] = Field(description="Intervalos disponibles (0 = solo el cierre diario)")
    default_minutes: int
    market_open: bool = Field(description="La sesión regular de NYSE está en curso")
    next_slot: datetime | None = Field(
        description="Próxima cotización programada (null si está desactivado)"
    )


class QuoteSettingsIn(BaseModel):
    interval_minutes: int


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


# --- Pares y comparador (2.5) -------------------------------------------------------------


class CompareMetricOut(BaseModel):
    key: str
    label: str
    format: Format
    group: str
    higher_is_better: bool | None = Field(
        description="None: la métrica no se califica (tamaño, beta, dividend yield)"
    )


class CompareGroupOut(BaseModel):
    key: str
    label: str
    scored: bool = Field(description="Entra al puntaje por categoría")


class CompareRowOut(BaseModel):
    ticker: str
    name: str | None
    type: Literal["stock", "etf"]
    sector: str | None
    industry: str | None
    as_of: date | None
    values: dict[str, float | None]
    na: dict[str, str]
    percentiles: dict[str, float | None] = Field(
        description="0–100 dentro del grupo; 100 = el mejor (ajustado a la dirección)"
    )
    scores: dict[str, float | None] = Field(
        description="Promedio de los percentiles por categoría (valoración, rentabilidad…)"
    )


class PeersOut(BaseModel):
    ticker: str
    sector: str | None
    industry: str | None
    sector_etf: str | None
    source: Literal["proveedor", "manual"] | None
    peers: list[str]
    metrics: list[CompareMetricOut]
    groups: list[CompareGroupOut]
    company: CompareRowOut | None
    rows: list[CompareRowOut] = Field(description="Pares con datos (sin la empresa)")
    median: dict[str, float | None] = Field(description="Mediana de los pares, sin la empresa")
    pending: list[str] = Field(description="Pares sin datos todavía: cargar con /compare/load")
    warnings: list[str]


class PeersIn(BaseModel):
    symbols: list[str] = Field(max_length=12)


class CompareOut(BaseModel):
    tickers: list[str]
    metrics: list[CompareMetricOut]
    groups: list[CompareGroupOut]
    rows: list[CompareRowOut]
    pending: list[str]


class LoadOut(BaseModel):
    ticker: str
    ok: bool
    error: str | None
    warnings: list[str]


class PerformanceSeriesOut(BaseModel):
    ticker: str
    values: list[float | None]


class PerformanceOut(BaseModel):
    range: Literal["6M", "1A", "3A", "5A"]
    dates: list[date]
    series: list[PerformanceSeriesOut]
    missing: list[str]


# --- Analistas, insiders, eventos y noticias (2.6) ----------------------------------------


class RecommendationOut(BaseModel):
    period: date
    strong_buy: int
    buy: int
    hold: int
    sell: int
    strong_sell: int


class PriceTargetOut(BaseModel):
    as_of: date
    low: float | None
    mean: float | None
    median: float | None
    high: float | None
    analysts: int | None
    upside_mean: float | None = Field(description="Promedio / precio − 1")


class SurpriseOut(BaseModel):
    period_end: date
    fiscal_year: int | None
    fiscal_quarter: int | None
    report_date: date | None
    eps_actual: float | None
    eps_estimate: float | None
    surprise_pct: float | None = Field(description="En fracción (0.036 = +3.6 %)")


class EstimateOut(BaseModel):
    period: Literal["0q", "+1q", "0y", "+1y"]
    label: str
    eps_avg: float | None
    eps_low: float | None
    eps_high: float | None
    eps_year_ago: float | None
    eps_growth: float | None
    eps_analysts: int | None
    revenue_avg: float | None
    revenue_low: float | None
    revenue_high: float | None
    revenue_growth: float | None
    revenue_analysts: int | None
    trend: dict[str, float | None] = Field(description="EPS promedio: current, 7d, 30d, 60d, 90d")
    revisions: dict[str, int | None] = Field(description="up_7d, up_30d, down_7d, down_30d")


class AnalystsOut(BaseModel):
    ticker: str
    available: bool
    note: str | None
    price: float | None
    recommendations: list[RecommendationOut]
    price_target: PriceTargetOut | None
    surprises: list[SurpriseOut]
    estimates_as_of: date | None
    estimates: list[EstimateOut]
    sources: list[SourceInfo]
    warnings: list[str]


class InsiderTradeOut(BaseModel):
    filing_date: date
    transaction_date: date | None
    name: str
    title: str | None
    code: str
    code_label: str
    shares: float = Field(description="Cambio en acciones (negativo = vende o entrega)")
    price: float | None
    value: float | None
    shares_after: float | None
    derivative: bool


class InsiderMonthOut(BaseModel):
    month: date
    bought: float = Field(description="Valor comprado en mercado (código P)")
    sold: float = Field(description="Valor vendido en mercado (código S)")
    net: float


class OwnershipSummaryOut(BaseModel):
    as_of: date
    insiders_pct: float | None
    institutions_pct: float | None
    institutions_float_pct: float | None
    institutions_count: int | None


class HolderOut(BaseModel):
    holder: str
    report_date: date
    shares: float | None
    value: float | None
    pct_outstanding: float | None
    change: float | None


class ShortInterestOut(BaseModel):
    settlement_date: date
    short_shares: float | None
    pct_float: float | None
    days_to_cover: float | None


class OwnershipOut(BaseModel):
    ticker: str
    available: bool
    note: str | None
    insiders: list[InsiderTradeOut]
    insider_months: list[InsiderMonthOut]
    summary: OwnershipSummaryOut | None
    holders: list[HolderOut]
    short_interest: list[ShortInterestOut]
    sources: list[SourceInfo]
    warnings: list[str]


class EventOut(BaseModel):
    date: date
    type: Literal["earnings", "ex_dividend", "dividend_payment", "split", "dividend"]
    label: str
    detail: str | None


class DividendYearOut(BaseModel):
    year: int
    dps: float
    payments: int
    growth: float | None
    partial: bool = Field(description="Año en curso: aún pueden faltar pagos")


class EventsOut(BaseModel):
    ticker: str
    upcoming: list[EventOut]
    recent: list[EventOut]
    dividends_by_year: list[DividendYearOut]
    sources: list[SourceInfo]
    warnings: list[str]


Sentiment = Literal["positiva", "neutral", "negativa"]


class NewsItemOut(BaseModel):
    published_at: datetime
    headline: str
    summary: str | None
    publisher: str | None
    url: str
    sentiment: Sentiment | None = Field(description="Tono del titular; None: sin calificar")
    sentiment_score: float | None = Field(description="P(positiva) − P(negativa), de −1 a 1")
    mentions: bool = Field(description="El titular menciona a la empresa: cuenta para el índice")


class SentimentTallyOut(BaseModel):
    count: int = Field(description="Titulares calificados que mencionan a la empresa")
    positive: int
    neutral: int
    negative: int
    average: float | None = Field(description="Puntaje promedio; N/A con pocos titulares")


class SentimentWindowOut(SentimentTallyOut):
    days: int


class SentimentDayOut(SentimentTallyOut):
    date: date


class NewsSentimentOut(BaseModel):
    model: str
    note: str | None = Field(description="Por qué hay titulares sin calificar")
    names: list[str] = Field(description="Ticker y nombres con los que se busca la mención")
    min_news: int = Field(description="Titulares necesarios para el promedio de una ventana")
    total: int = Field(description="Noticias de los últimos 30 días")
    mentioning: int = Field(description="De ellas, las que mencionan a la empresa")
    unscored: int
    week: SentimentWindowOut
    month: SentimentWindowOut
    daily: list[SentimentDayOut] = Field(description="30 días, del más antiguo al más reciente")


class NewsOut(BaseModel):
    ticker: str
    items: list[NewsItemOut]
    sentiment: NewsSentimentOut
    sources: list[SourceInfo]
    warnings: list[str]


# --- Dashboard de mercado (2.7) ------------------------------------------------------------


class QuoteOut(BaseModel):
    symbol: str
    name: str
    price: float | None
    as_of: date | None
    returns: dict[str, float | None] = Field(
        description="Rendimiento total: 1D, 1S, 1M, 3M, YTD, 1A"
    )
    spark: list[float]


class SectorOut(QuoteOut):
    sector: str


class MacroPointOut(BaseModel):
    date: date
    value: float


class MacroOut(BaseModel):
    series_id: str
    label: str
    group: str
    unit: Literal["percent", "index"]
    note: str | None
    last: MacroPointOut | None
    previous: MacroPointOut | None
    year_ago: MacroPointOut | None
    history: list[MacroPointOut]


class CurvePointOut(BaseModel):
    label: str
    years: float
    value: float | None


class YieldCurveOut(BaseModel):
    as_of: date | None
    year_ago_date: date | None
    today: list[CurvePointOut]
    year_ago: list[CurvePointOut]


class MoverOut(BaseModel):
    ticker: str
    name: str | None
    price: float | None
    change_1d: float | None


class WatchEventOut(BaseModel):
    ticker: str
    date: date
    type: Literal["earnings", "ex_dividend", "dividend_payment"]
    label: str
    detail: str | None


class MarketOut(BaseModel):
    as_of: date | None = Field(description="Último cierre del S&P 500 (SPY)")
    indices: list[QuoteOut]
    sectors: list[SectorOut]
    macro: list[MacroOut]
    macro_range: Literal["1A", "5A", "20A"]
    yield_curve: YieldCurveOut
    gainers: list[MoverOut]
    losers: list[MoverOut]
    events: list[WatchEventOut]
    pending_symbols: list[str] = Field(
        description="Índices o ETFs sin precios: cargar con /compare/load"
    )
    pending_series: list[str] = Field(
        description="Series de FRED sin datos: cargar con /market/series"
    )
    warnings: list[str]


# --- Marcadores de eventos en la gráfica (2.8) ---------------------------------------------


class ChartEventOut(BaseModel):
    date: date
    type: Literal["earnings", "filing", "dividend", "split", "insider_buy", "insider_sell"]
    label: str
    detail: str | None


class ChartEventsOut(BaseModel):
    ticker: str
    events: list[ChartEventOut]
    warnings: list[str]


# --- Portafolio (3.1) ---------------------------------------------------------------------

TransactionKind = Literal["buy", "sell", "dividend", "deposit", "withdrawal"]


class TransactionIn(BaseModel):
    """Como se hizo ese día: cantidad y precio sin ajustar por splits posteriores."""

    type: TransactionKind
    date: date
    ticker: str | None = Field(None, max_length=16, description="Compra, venta o dividendo")
    quantity: Decimal | None = Field(None, description="Acciones (compra o venta)")
    price: Decimal | None = Field(None, description="Precio por acción (compra o venta)")
    fees: Decimal = Field(Decimal(0), description="Comisión total (compra o venta)")
    amount: Decimal | None = Field(None, description="Monto (dividendo, depósito o retiro)")
    notes: str | None = Field(None, max_length=500)


class TransactionOut(BaseModel):
    id: int
    type: TransactionKind
    date: date
    ticker: str | None
    name: str | None
    quantity: float | None
    price: float | None
    fees: float
    amount: float | None
    cash: float = Field(description="Efecto en el efectivo, con signo y comisión")
    split_factor: float = Field(description="Acciones de hoy por cada acción de esa fecha")
    realized: float | None = Field(description="Ganancia realizada (solo ventas)")
    notes: str | None
    warning: str | None = Field(description="Aviso si el precio no cuadra con el de ese día")


class ImportIn(BaseModel):
    csv: str = Field(max_length=1_000_000, description="Contenido del archivo")


class ImportRowOut(BaseModel):
    line: int
    status: Literal["new", "duplicate", "error"]
    error: str | None
    type: TransactionKind | None
    date: date | None
    ticker: str | None
    quantity: float | None
    price: float | None
    fees: float | None
    amount: float | None
    notes: str | None


class ImportOut(BaseModel):
    rows: list[ImportRowOut]
    new: int
    duplicates: int
    errors: int
    imported: int = Field(description="Transacciones guardadas (0 en la revisión)")
    pending_tickers: list[str] = Field(description="Tickers cuyos precios falta descargar")


class PositionOut(BaseModel):
    ticker: str
    name: str | None
    type: Literal["stock", "etf"]
    sector: str | None
    quantity: float = Field(description="Acciones de hoy (ajustadas por splits)")
    avg_cost: float | None
    cost: float
    price: float | None
    price_date: date | None
    change_1d: float | None
    value: float
    weight: float | None = Field(description="Parte del valor total, con efectivo")
    unrealized: float
    unrealized_pct: float | None
    realized: float
    dividends: float
    total: float = Field(description="No realizada + realizada + dividendos")
    opened: date | None


class PortfolioTotals(BaseModel):
    value: float
    market_value: float
    cash: float
    cost: float
    unrealized: float
    unrealized_pct: float | None
    realized: float
    dividends: float
    gain: float = Field(description="Valor − aportado neto")
    deposits: float
    implicit: float = Field(description="Compras sin efectivo registrado: aportación implícita")
    withdrawals: float
    net_contributed: float = Field(description="Depósitos + implícitas − retiros")
    day_change: float | None
    day_change_pct: float | None
    twr: MetricOut
    twr_annualized: MetricOut
    xirr: MetricOut


class PortfolioOut(BaseModel):
    as_of: date | None = Field(description="Último cierre de las posiciones abiertas")
    since: date | None = Field(description="Primera transacción")
    transactions: int
    totals: PortfolioTotals | None
    positions: list[PositionOut]
    closed: list[PositionOut]
    warnings: list[str]


class PortfolioSeriesOut(BaseModel):
    dates: list[date] = Field(description="Desde la sesión previa al primer movimiento")
    portfolio: list[float] = Field(description="TWR en base 100")
    benchmark: list[float | None] = Field(description="Con dividendos, en base 100")
    value: list[float | None]
    contributed: list[float | None] = Field(description="Aportado neto acumulado")


class PortfolioPeriods(BaseModel):
    portfolio: dict[str, float | None] = Field(
        description="TWR por periodo; START es desde el inicio"
    )
    benchmark: dict[str, float | None]


class AllocationOut(BaseModel):
    label: str
    kind: Literal["sector", "position", "cash"]
    name: str | None = None
    value: float
    weight: float
    tickers: list[str]


class RiskColumnOut(BaseModel):
    since: date | None
    sessions: int
    metrics: dict[str, MetricOut]


class PortfolioRiskOut(BaseModel):
    history: RiskColumnOut = Field(description="Tu historial: hasta 252 sesiones")
    current: RiskColumnOut | None = Field(
        description="Los pesos de hoy aplicados a las últimas 252 sesiones"
    )
    benchmark: RiskColumnOut
    short_history: list[str] = Field(description="Posiciones con menos de 252 sesiones de precios")
    risk_free_note: str | None


class CorrelationsOut(BaseModel):
    tickers: list[str]
    matrix: list[list[float | None]]


class PortfolioAnalysisOut(BaseModel):
    benchmark: str
    as_of: date
    periods: PortfolioPeriods
    series: PortfolioSeriesOut
    sectors: list[AllocationOut]
    positions: list[AllocationOut]
    risk: PortfolioRiskOut
    correlations: CorrelationsOut | None = Field(description="Nulo con menos de dos posiciones")


class DividendMonthOut(BaseModel):
    month: str = Field(description="AAAA-MM")
    amount: float


class DividendRowOut(BaseModel):
    ticker: str
    name: str | None
    date: date  # ex, o la capturada si no corresponde a ninguna
    shares: float | None
    per_share: float | None
    calculated: float | None
    amount: float
    transaction_id: int | None = Field(description="La captura que corrige al calculado")


class DividendTickerOut(BaseModel):
    ticker: str
    name: str | None
    quantity: float
    dps_ttm: float
    projected: float
    yield_current: float | None
    yield_on_cost: float | None
    last_12m: float
    received: float


class UpcomingDividendOut(BaseModel):
    ticker: str
    name: str | None
    date: date
    per_share: float | None
    estimated: float | None


class PortfolioDividendsOut(BaseModel):
    as_of: date
    received: float
    last_12m: float
    projected_12m: float
    yield_current: float | None
    yield_on_cost: float | None
    months: list[DividendMonthOut]
    tickers: list[DividendTickerOut]
    upcoming: list[UpcomingDividendOut]
    rows: list[DividendRowOut] = Field(description="Del más reciente al más antiguo")


# --- Alertas (3.2) -------------------------------------------------------------------------

AlertKind = Literal["price", "sma_cross", "rsi", "score", "earnings"]
AlertScope = Literal["ticker", "watchlist", "portfolio", "tracked"]
AlertDirection = Literal["above", "below", "up", "down"]
AlertScore = Literal["piotroski", "altman_zone"]


class AlertRuleIn(BaseModel):
    """Solo se usan los campos del tipo: `price` (direction above/below y level), `sma_cross`
    (direction up/down), `rsi` (direction y threshold), `score` (score) y `earnings` (days)."""

    kind: AlertKind
    scope: AlertScope
    ticker: str | None = Field(None, max_length=16, description="Solo con alcance `ticker`")
    direction: AlertDirection | None = None
    level: float | None = Field(None, description="Precio de hoy (sin ajustar por splits)")
    threshold: float | None = Field(None, description="Umbral del RSI (0–100)")
    score: AlertScore | None = None
    days: int | None = Field(None, description="Ventana de `earnings` (1–60 días, 7 por omisión)")
    note: str | None = Field(None, max_length=200, description="Se agrega al aviso")


class AlertRulePatch(BaseModel):
    active: bool | None = Field(None, description="Pausar o reanudar (reanudar empieza de cero)")
    note: str | None = Field(None, max_length=200)


class AlertStateOut(BaseModel):
    ticker: str
    as_of: date = Field(description="Última sesión (o día) revisada")
    met: bool | None = Field(
        description="Se cumple hoy (precio, medias, RSI) o hay reporte en la ventana; "
        "null en scores o si no se pudo medir"
    )
    summary: str | None = Field(description="Lo último que vio la regla")


class AlertRuleOut(BaseModel):
    id: int
    kind: AlertKind
    scope: AlertScope
    ticker: str | None
    name: str | None
    direction: AlertDirection | None
    level: float | None = Field(description="Nivel capturado")
    level_adjusted: float | None = Field(description="Nivel de hoy si hubo splits después")
    threshold: float | None
    score: AlertScore | None
    days: int | None
    active: bool
    note: str | None
    description: str = Field(description="La condición en palabras")
    scope_label: str = Field(description="El ticker o el grupo que revisa")
    created_at: datetime
    events: int = Field(description="Avisos generados")
    last_event: date | None
    states: list[AlertStateOut] = Field(description="Por ticker; los que cumplen primero")


class TelegramStatusOut(BaseModel):
    configured: bool = Field(description="Hay TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en .env")


class AlertRulesOut(BaseModel):
    rules: list[AlertRuleOut]
    telegram: TelegramStatusOut


class AlertEventOut(BaseModel):
    """Aviso. `date` es la sesión (o el día) en que se cumplió."""

    id: int
    rule_id: int | None = Field(description="null si la regla se borró")
    ticker: str
    date: date
    kind: AlertKind
    message: str
    note: str | None
    created_at: datetime = Field(description="Cuándo se detectó")
    read: bool
    notified: bool = Field(description="Se envió por Telegram")


class AlertEventsOut(BaseModel):
    unread: int
    total: int
    items: list[AlertEventOut] = Field(description="Del más reciente al más antiguo")


class AlertReadIn(BaseModel):
    ids: list[int] | None = Field(None, description="Sin ids: todos los avisos")


class UnreadOut(BaseModel):
    unread: int


class TelegramTestOut(BaseModel):
    ok: bool
    error: str | None


# --- Backtesting (3.3) -------------------------------------------------------------------

BacktestFrequency = Literal["month", "quarter", "year"]


class BacktestCommonIn(BaseModel):
    start: date | None = Field(
        default=None, description="Primera sesión; por omisión, 10 años antes del fin"
    )
    end: date | None = Field(
        default=None, description="Última sesión; por omisión, el último cierre"
    )
    capital: float = Field(default=10_000, gt=0, le=1e9, description="Capital inicial en USD")
    cost_pct: float = Field(
        default=0.1,
        ge=0,
        le=5,
        description="Costo de cada compra o venta, en % del monto (comisión + deslizamiento)",
    )


class SmaBacktestIn(BacktestCommonIn):
    """Comprado mientras la SMA rápida está arriba de la lenta; en efectivo si no."""

    kind: Literal["sma_cross"] = "sma_cross"
    ticker: str = Field(min_length=1, max_length=16)
    fast: int = Field(default=50, ge=2, le=400)
    slow: int = Field(default=200, ge=3, le=400)


class ScreenBacktestIn(BacktestCommonIn):
    """Cada periodo compra en partes iguales lo que pasa los filtros (o los N primeros)."""

    kind: Literal["screen"] = "screen"
    universe: Literal["watchlist", "tickers"] = "watchlist"
    tickers: list[str] = Field(default=[], max_length=40, description="Con universe = tickers")
    filters: list[ScreenFilter] = []
    sort: ScreenSort | None = None
    max_positions: int | None = Field(default=None, ge=1, le=50)
    frequency: BacktestFrequency = "quarter"
    label: str | None = Field(default=None, max_length=80, description="Nombre del filtro")


BacktestIn = Annotated[SmaBacktestIn | ScreenBacktestIn, Field(discriminator="kind")]


class BacktestLineOut(BaseModel):
    key: Literal["strategy", "buy_hold", "universe", "benchmark"]
    label: str
    values: list[float] = Field(description="Valor de la cartera al cierre de cada sesión")
    final_value: float
    total_return: float
    cagr: float | None
    volatility: float | None
    sharpe: float | None
    max_drawdown: float | None
    max_drawdown_peak: date | None
    max_drawdown_trough: date | None


class BacktestStatsOut(BaseModel):
    trades: int
    closed: int
    win_rate: float | None = Field(description="Operaciones cerradas con ganancia")
    average: float | None = Field(description="Rendimiento promedio de las cerradas")
    best: float | None
    worst: float | None
    exposure: float = Field(description="Fracción de sesiones con alguna posición")
    average_invested: float
    costs: float = Field(description="Costos pagados en total, en USD")


class BacktestTradeOut(BaseModel):
    ticker: str
    entry_date: date
    entry_price: float = Field(description="Apertura ajustada por splits y dividendos")
    exit_date: date | None = Field(description="Vacía si sigue abierta al final")
    exit_price: float
    return_: float = Field(alias="return", description="Con dividendos y sin costos")
    sessions: int

    model_config = {"populate_by_name": True}


class BacktestPickOut(BaseModel):
    ticker: str
    value: float | None = Field(description="Valor del campo de orden")
    filed: date | None = Field(description="Filing cuyos fundamentales se usaron")


class BacktestRebalanceOut(BaseModel):
    signal: date = Field(description="Cierre con el que se evaluó el filtro")
    executed: date | None = Field(description="Apertura en la que se operó")
    evaluated: int
    passed: int
    picks: list[BacktestPickOut]


class BacktestOut(BaseModel):
    kind: Literal["sma_cross", "screen"]
    title: str
    start: date
    end: date
    capital: float
    cost_pct: float
    dates: list[date]
    lines: list[BacktestLineOut] = Field(description="La estrategia primero")
    drawdown: list[float] = Field(description="De la estrategia, alineado con `dates`")
    stats: BacktestStatsOut
    trades: list[BacktestTradeOut]
    rebalances: list[BacktestRebalanceOut]
    warnings: list[str]
    pit_computed: int = Field(description="Estados point-in-time calculados en esta corrida")
