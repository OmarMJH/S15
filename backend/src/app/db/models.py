"""Modelo de datos del MVP (PLAN.md 3.2).

Convenciones:
- `double precision` (float) para datos de mercado y métricas; `numeric` para el portafolio.
- Cada registro de datos externos guarda su `source` y `loaded_at`.
- Las llaves naturales permiten upsert idempotente (PLAN.md 3.1).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def _loaded_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# --- Catálogo e instrumentos -------------------------------------------------------------


class TickerCatalog(Base):
    """Catálogo completo de la SEC (`company_tickers.json`) para la búsqueda."""

    __tablename__ = "ticker_catalog"

    ticker: Mapped[str] = mapped_column(String(16), primary_key=True)
    cik: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    exchange: Mapped[str | None] = mapped_column(String(32))
    updated_at: Mapped[datetime] = _loaded_at()


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (CheckConstraint("type IN ('stock', 'etf')", name="type"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    type: Mapped[str] = mapped_column(String(8), nullable=False, default="stock")
    name: Mapped[str | None] = mapped_column(String(255))
    cik: Mapped[int | None] = mapped_column(Integer, index=True)
    exchange: Mapped[str | None] = mapped_column(String(32))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = _loaded_at()


class CompanyProfile(Base):
    __tablename__ = "company_profiles"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    sic: Mapped[str | None] = mapped_column(String(4))
    sic_description: Mapped[str | None] = mapped_column(String(255))
    sector: Mapped[str | None] = mapped_column(String(64))
    industry: Mapped[str | None] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    employees: Mapped[int | None] = mapped_column(Integer)
    website: Mapped[str | None] = mapped_column(String(255))
    fiscal_year_end: Mapped[str | None] = mapped_column(String(4))  # MMDD, como lo da la SEC
    filer_type: Mapped[str | None] = mapped_column(String(8))  # 10-K / 20-F / 40-F
    # Versión de la normalización con la que se calcularon sus fundamentales (ver
    # `services.fundamentals.normalization_version`).
    normalization_version: Mapped[str | None] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[datetime] = _loaded_at()


class Peer(Base):
    """Pares de una empresa (PLAN.md 1.10). `source`: proveedor (`finnhub`) o `manual`.

    Si hay alguno manual, la lista es del usuario y el job ya no la reemplaza.
    """

    __tablename__ = "peers"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    peer_symbol: Mapped[str] = mapped_column(String(16), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


# --- Mercado -----------------------------------------------------------------------------


class PriceDaily(Base):
    __tablename__ = "prices_daily"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    open: Mapped[float | None] = mapped_column(Double)
    high: Mapped[float | None] = mapped_column(Double)
    low: Mapped[float | None] = mapped_column(Double)
    close: Mapped[float] = mapped_column(Double, nullable=False)  # ajustado por splits
    adj_close: Mapped[float] = mapped_column(Double, nullable=False)  # splits + dividendos
    volume: Mapped[int | None] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class CorporateAction(Base):
    __tablename__ = "corporate_actions"
    __table_args__ = (CheckConstraint("type IN ('dividend', 'split')", name="type"),)

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    type: Mapped[str] = mapped_column(String(8), primary_key=True)
    value: Mapped[float] = mapped_column(Double, nullable=False)  # monto o factor del split
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


# --- Fundamentales -----------------------------------------------------------------------


class XbrlFact(Base):
    """Hechos XBRL de los tags del mapa de conceptos. El JSON completo queda en raw_responses."""

    __tablename__ = "xbrl_facts"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id",
            "taxonomy",
            "tag",
            "unit",
            "period_start",
            "period_end",
            "accession",
            name="uq_xbrl_facts_natural_key",
            postgresql_nulls_not_distinct=True,  # period_start es nulo en saldos
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False
    )
    taxonomy: Mapped[str] = mapped_column(String(16), nullable=False)
    tag: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    accession: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[float] = mapped_column(Double, nullable=False)
    form: Mapped[str] = mapped_column(String(16), nullable=False)
    filed: Mapped[date] = mapped_column(Date, nullable=False)
    fy: Mapped[int | None] = mapped_column(Integer)
    fp: Mapped[str | None] = mapped_column(String(4))
    frame: Mapped[str | None] = mapped_column(String(16))
    loaded_at: Mapped[datetime] = _loaded_at()


class Financial(Base):
    """Estados financieros normalizados por concepto y periodo."""

    __tablename__ = "financials"
    __table_args__ = (CheckConstraint("period_type IN ('Q', 'FY', 'TTM')", name="period_type"),)

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    period_type: Mapped[str] = mapped_column(String(3), primary_key=True)
    period_end: Mapped[date] = mapped_column(Date, primary_key=True)
    concept: Mapped[str] = mapped_column(String(64), primary_key=True)
    period_start: Mapped[date | None] = mapped_column(Date)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    fiscal_quarter: Mapped[int | None] = mapped_column(SmallInteger)
    value: Mapped[float] = mapped_column(Double, nullable=False)
    source_tag: Mapped[str | None] = mapped_column(String(255))
    derived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    filed: Mapped[date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class FundamentalMetric(Base):
    """Ratios que no dependen del precio. `na_reason` explica un valor N/A."""

    __tablename__ = "fundamental_metrics"
    __table_args__ = (CheckConstraint("period_type IN ('Q', 'FY', 'TTM')", name="period_type"),)

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    period_type: Mapped[str] = mapped_column(String(3), primary_key=True)
    period_end: Mapped[date] = mapped_column(Date, primary_key=True)
    metric: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[float | None] = mapped_column(Double)
    na_reason: Mapped[str | None] = mapped_column(String(255))
    loaded_at: Mapped[datetime] = _loaded_at()


class Score(Base):
    """Scores de calidad por año fiscal (PLAN.md 1.8): `piotroski`, `altman_z` y `beneish_m`.

    `details` guarda los criterios (Piotroski), los componentes, el modelo y la zona (Altman) o
    los 8 índices y la señal (Beneish), y el motivo si el valor es N/A. La Z de Altman usa el
    precio al cierre del año fiscal.
    """

    __tablename__ = "scores"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    period_end: Mapped[date] = mapped_column(Date, primary_key=True)
    score: Mapped[str] = mapped_column(String(32), primary_key=True)
    fiscal_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    value: Mapped[float | None] = mapped_column(Double)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    loaded_at: Mapped[datetime] = _loaded_at()


# --- Analistas, eventos y flujos (fase 2, entregable 2.6) --------------------------------


def _instrument_pk() -> Mapped[int]:
    return mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True)


class AnalystRecommendation(Base):
    """Conteo mensual de recomendaciones (Finnhub). `period` = primer día del mes."""

    __tablename__ = "analyst_recommendations"

    instrument_id: Mapped[int] = _instrument_pk()
    period: Mapped[date] = mapped_column(Date, primary_key=True)
    strong_buy: Mapped[int] = mapped_column(Integer, nullable=False)
    buy: Mapped[int] = mapped_column(Integer, nullable=False)
    hold: Mapped[int] = mapped_column(Integer, nullable=False)
    sell: Mapped[int] = mapped_column(Integer, nullable=False)
    strong_sell: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class PriceTarget(Base):
    """Precio objetivo del consenso, uno por día de consulta (la historia se acumula)."""

    __tablename__ = "price_targets"

    instrument_id: Mapped[int] = _instrument_pk()
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    low: Mapped[float | None] = mapped_column(Double)
    mean: Mapped[float | None] = mapped_column(Double)
    median: Mapped[float | None] = mapped_column(Double)
    high: Mapped[float | None] = mapped_column(Double)
    analysts: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class Estimate(Base):
    """Estimados de EPS e ingresos por periodo (`0q`, `+1q`, `0y`, `+1y`), uno por día.

    `trend`: EPS promedio hoy y hace 7/30/60/90 días; `revisions`: revisiones al alza y a la
    baja en 7 y 30 días.
    """

    __tablename__ = "estimates"

    instrument_id: Mapped[int] = _instrument_pk()
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    period: Mapped[str] = mapped_column(String(4), primary_key=True)
    eps_avg: Mapped[float | None] = mapped_column(Double)
    eps_low: Mapped[float | None] = mapped_column(Double)
    eps_high: Mapped[float | None] = mapped_column(Double)
    eps_year_ago: Mapped[float | None] = mapped_column(Double)
    eps_growth: Mapped[float | None] = mapped_column(Double)
    eps_analysts: Mapped[int | None] = mapped_column(Integer)
    revenue_avg: Mapped[float | None] = mapped_column(Double)
    revenue_low: Mapped[float | None] = mapped_column(Double)
    revenue_high: Mapped[float | None] = mapped_column(Double)
    revenue_growth: Mapped[float | None] = mapped_column(Double)
    revenue_analysts: Mapped[int | None] = mapped_column(Integer)
    trend: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    revisions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class Earnings(Base):
    """EPS real contra estimado por trimestre (Finnhub da 4; la historia se acumula)."""

    __tablename__ = "earnings"

    instrument_id: Mapped[int] = _instrument_pk()
    period_end: Mapped[date] = mapped_column(Date, primary_key=True)
    fiscal_year: Mapped[int | None] = mapped_column(Integer)
    fiscal_quarter: Mapped[int | None] = mapped_column(SmallInteger)
    report_date: Mapped[date | None] = mapped_column(Date)
    eps_actual: Mapped[float | None] = mapped_column(Double)
    eps_estimate: Mapped[float | None] = mapped_column(Double)
    surprise_pct: Mapped[float | None] = mapped_column(Double)  # en %, como lo da Finnhub
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class CalendarEvent(Base):
    """Eventos con fecha: `earnings`, `ex_dividend` y `dividend_payment`."""

    __tablename__ = "calendar_events"

    instrument_id: Mapped[int] = _instrument_pk()
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    type: Mapped[str] = mapped_column(String(24), primary_key=True)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class InsiderTransaction(Base):
    """Línea de un Formulario 4. `code`: P compra, S venta, M ejercicio, A otorgamiento…"""

    __tablename__ = "insider_transactions"

    instrument_id: Mapped[int] = _instrument_pk()
    provider_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    filing_date: Mapped[date] = mapped_column(Date, nullable=False)
    transaction_date: Mapped[date | None] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    code: Mapped[str] = mapped_column(String(8), nullable=False)
    shares: Mapped[float] = mapped_column(Double, nullable=False)
    price: Mapped[float | None] = mapped_column(Double)
    value: Mapped[float | None] = mapped_column(Double)
    shares_after: Mapped[float | None] = mapped_column(Double)
    derivative: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class InsiderRoster(Base):
    """Cargo de cada insider (yfinance): completa las transacciones de Finnhub, que no lo traen."""

    __tablename__ = "insider_roster"

    instrument_id: Mapped[int] = _instrument_pk()
    name: Mapped[str] = mapped_column(String(255), primary_key=True)  # en mayúsculas
    position: Mapped[str | None] = mapped_column(String(255))
    shares: Mapped[float | None] = mapped_column(Double)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class InstitutionalHolding(Base):
    """Principales tenedores institucionales (13F, ~45 días de rezago)."""

    __tablename__ = "institutional_holdings"

    instrument_id: Mapped[int] = _instrument_pk()
    report_date: Mapped[date] = mapped_column(Date, primary_key=True)
    holder: Mapped[str] = mapped_column(String(255), primary_key=True)
    shares: Mapped[float | None] = mapped_column(Double)
    value: Mapped[float | None] = mapped_column(Double)
    pct_outstanding: Mapped[float | None] = mapped_column(Double)
    change: Mapped[float | None] = mapped_column(Double)  # cambio % de acciones en el trimestre
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class OwnershipSummary(Base):
    """% en manos de insiders e instituciones y número de instituciones, uno por consulta."""

    __tablename__ = "ownership_summary"

    instrument_id: Mapped[int] = _instrument_pk()
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    insiders_pct: Mapped[float | None] = mapped_column(Double)
    institutions_pct: Mapped[float | None] = mapped_column(Double)
    institutions_float_pct: Mapped[float | None] = mapped_column(Double)
    institutions_count: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class ShortInterest(Base):
    """Short interest quincenal (FINRA vía yfinance); la historia se acumula."""

    __tablename__ = "short_interest"

    instrument_id: Mapped[int] = _instrument_pk()
    settlement_date: Mapped[date] = mapped_column(Date, primary_key=True)
    short_shares: Mapped[float | None] = mapped_column(Double)
    pct_float: Mapped[float | None] = mapped_column(Double)
    days_to_cover: Mapped[float | None] = mapped_column(Double)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


class News(Base):
    """Noticias de cada ticker (se conservan 90 días). Llave: ticker + URL, porque una misma
    nota puede ser de varias empresas de la lista.

    El sentimiento del titular (3.4) lo pone `services/sentiment.py`: la etiqueta, el puntaje
    P(positiva) − P(negativa) y el modelo que lo calculó (si cambia, se vuelve a calificar).
    """

    __tablename__ = "news"
    __table_args__ = (
        Index("ix_news_instrument_published", "instrument_id", "published_at"),
        CheckConstraint("sentiment IN ('positiva', 'neutral', 'negativa')", name="sentiment"),
    )

    instrument_id: Mapped[int] = _instrument_pk()
    url: Mapped[str] = mapped_column(Text, primary_key=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    headline: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(String(255))
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()
    sentiment: Mapped[str | None] = mapped_column(String(8))
    sentiment_score: Mapped[float | None] = mapped_column(Double)
    sentiment_model: Mapped[str | None] = mapped_column(String(64))


# --- Macro -------------------------------------------------------------------------------


class MacroSeries(Base):
    __tablename__ = "macro_series"

    series_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    units: Mapped[str | None] = mapped_column(String(64))
    frequency: Mapped[str | None] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[datetime] = _loaded_at()


class MacroObservation(Base):
    __tablename__ = "macro_observations"

    series_id: Mapped[str] = mapped_column(
        ForeignKey("macro_series.series_id", ondelete="CASCADE"), primary_key=True
    )
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[float] = mapped_column(Double, nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


# --- Operación ---------------------------------------------------------------------------


class RawResponse(Base):
    """Respuesta cruda de un proveedor (comprimida con gzip) para reprocesar y depurar."""

    __tablename__ = "raw_responses"
    __table_args__ = (Index("ix_raw_responses_lookup", "provider", "endpoint", "fetched_at"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(255), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    instrument_id: Mapped[int | None] = mapped_column(
        ForeignKey("instruments.id", ondelete="SET NULL"), index=True
    )
    fetched_at: Mapped[datetime] = _loaded_at()
    status: Mapped[int | None] = mapped_column(SmallInteger)
    payload: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class ApiCall(Base):
    """Bitácora de llamadas a proveedores. Alimenta el uso de cuota."""

    __tablename__ = "api_calls"
    __table_args__ = (Index("ix_api_calls_provider_ts", "provider", "ts"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(255), nullable=False)
    ts: Mapped[datetime] = _loaded_at()
    status: Mapped[int | None] = mapped_column(SmallInteger)  # nulo si no hubo respuesta
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)


class DataFreshness(Base):
    """Última carga por instrumento y dataset. `instrument_id` nulo = dataset global."""

    __tablename__ = "data_freshness"
    __table_args__ = (
        UniqueConstraint(
            "instrument_id",
            "dataset",
            name="uq_data_freshness_natural_key",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    instrument_id: Mapped[int | None] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE")
    )
    dataset: Mapped[str] = mapped_column(String(64), nullable=False)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(32))


class DataIssue(Base):
    """Resultado de los controles de calidad (PLAN.md 5.6)."""

    __tablename__ = "data_issues"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    instrument_id: Mapped[int | None] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), index=True
    )
    dataset: Mapped[str] = mapped_column(String(64), nullable=False)
    check: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    detected_at: Mapped[datetime] = _loaded_at()
    resolved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class JobRun(Base):
    """Ejecuciones de los jobs del worker (PLAN.md 2.3).

    `scheduled_for` es el horario que cubre la ejecución. Si WSL estuvo cerrado varios
    horarios, solo se registra (y se corre) el más reciente. `request_id` liga las ejecuciones
    que pidió el botón "Actualizar ahora".
    """

    __tablename__ = "job_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'success', 'partial', 'error', 'interrupted')", name="status"
        ),
        Index("ix_job_runs_job_started_at", "job", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    job: Mapped[str] = mapped_column(String(64), nullable=False)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[int | None] = mapped_column(
        ForeignKey("job_requests.id", ondelete="SET NULL"), index=True
    )


class JobRequest(Base):
    """Solicitud manual de actualización ("Actualizar ahora", PLAN.md 2.3).

    La API la deja en la base y el worker la toma en su siguiente ciclo (< 1 min), así nunca
    corren dos actualizaciones a la vez.
    """

    __tablename__ = "job_requests"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    job: Mapped[str] = mapped_column(String(64), nullable=False)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    picked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Datos del usuario -------------------------------------------------------------------


class WatchlistItem(Base):
    """Ticker de la lista de interés: universo del screener y de la actualización diaria."""

    __tablename__ = "watchlist_items"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    added_at: Mapped[datetime] = _loaded_at()
    notes: Mapped[str | None] = mapped_column(Text)


class Tag(Base):
    """Etiqueta de la lista (ej. "dividendos"). `color`: posición 1–6 de la paleta categórica."""

    __tablename__ = "tags"
    __table_args__ = (CheckConstraint("color BETWEEN 1 AND 6", name="color"),)

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    color: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = _loaded_at()


class WatchlistItemTag(Base):
    __tablename__ = "watchlist_item_tags"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("watchlist_items.instrument_id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)


class SavedScreen(Base):
    """Filtro guardado del screener: filtros, columnas visibles y orden (PLAN.md 1.11)."""

    __tablename__ = "saved_screens"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    filters: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    columns: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    sort: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _loaded_at()
    updated_at: Mapped[datetime] = _loaded_at()


class DcfScenario(Base):
    """Escenario guardado de la valoración: supuestos y resultado al guardarlo (PLAN.md 1.9)."""

    __tablename__ = "dcf_scenarios"
    __table_args__ = (
        UniqueConstraint("instrument_id", "name", name="uq_dcf_scenarios_instrument_name"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    assumptions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _loaded_at()


class PortfolioTransaction(Base):
    """Operación o movimiento de efectivo del portafolio (PLAN.md 1.15), como se hizo ese día.

    - `buy`, `sell`: cantidad, precio por acción y comisión, sin ajustar por splits posteriores.
    - `dividend`: monto recibido; reemplaza al calculado con el historial de dividendos.
    - `deposit`, `withdrawal`: monto, sin instrumento.

    Las posiciones, el efectivo y las ganancias no se guardan: se calculan con todas las filas
    (`analytics.portfolio`).
    """

    __tablename__ = "portfolio_transactions"
    __table_args__ = (
        CheckConstraint(
            "type IN ('buy', 'sell', 'dividend', 'deposit', 'withdrawal')", name="type"
        ),
        CheckConstraint(
            "CASE WHEN type IN ('buy', 'sell') THEN instrument_id IS NOT NULL AND quantity > 0 "
            "AND price >= 0 AND quantity IS NOT NULL AND price IS NOT NULL AND amount IS NULL "
            "ELSE quantity IS NULL AND price IS NULL AND fees = 0 AND amount IS NOT NULL "
            "AND amount >= 0 AND (instrument_id IS NOT NULL) = (type = 'dividend') END",
            name="fields",
        ),
        CheckConstraint("fees >= 0", name="fees"),
        Index("ix_portfolio_transactions_date", "date"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    # RESTRICT: borrar un instrumento nunca debe llevarse el historial del usuario.
    instrument_id: Mapped[int | None] = mapped_column(
        ForeignKey("instruments.id", ondelete="RESTRICT"), index=True
    )
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    price: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    fees: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False, default=Decimal(0))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _loaded_at()
    updated_at: Mapped[datetime] = _loaded_at()


class MetricsSnapshot(Base):
    """Foto diaria de cada ticker de la lista: último valor de cada métrica y señal.

    Alimenta el screener y el dashboard (PLAN.md 2.5). `as_of` es la fecha del último precio.
    """

    __tablename__ = "metrics_snapshot"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


# --- Alertas (fase 3, entregable 3.2) ----------------------------------------------------

ALERT_KINDS = ("price", "sma_cross", "rsi", "score", "earnings")
ALERT_SCOPES = ("ticker", "watchlist", "portfolio", "tracked")


class AlertRule(Base):
    """Regla de alerta (PLAN.md 1.15).

    - `scope`: `ticker` (una acción, `instrument_id`), `watchlist` (la lista de interés),
      `portfolio` (las posiciones abiertas) o `tracked` (ambas).
    - `params` (JSON) según `kind`: `price` → `direction` (above/below) y `level`;
      `sma_cross` → `direction` (up/down); `rsi` → `direction` y `threshold`;
      `score` → `score` (piotroski/altman_zone); `earnings` → `days`.
    - `base_date`: sesión del cierre con que se capturó el nivel de precio; los splits
      posteriores lo ajustan, como las transacciones del portafolio.
    """

    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint(f"kind IN {ALERT_KINDS}", name="kind"),
        CheckConstraint(f"scope IN {ALERT_SCOPES}", name="scope"),
        CheckConstraint("(scope = 'ticker') = (instrument_id IS NOT NULL)", name="instrument"),
        CheckConstraint("kind <> 'price' OR scope = 'ticker'", name="price_ticker"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    instrument_id: Mapped[int | None] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), index=True
    )
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    base_date: Mapped[date | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _loaded_at()
    updated_at: Mapped[datetime] = _loaded_at()


class AlertState(Base):
    """Lo último que vio una regla en cada instrumento: así solo avisa cuando cambia.

    `state` es la condición (sí/no), el valor del score o la fecha del próximo reporte
    ("" si no hay en la ventana); nulo mientras no se pueda medir. `as_of` es la última
    sesión revisada: con WSL cerrado varios días, se revisan todas las que faltan.
    """

    __tablename__ = "alert_states"

    rule_id: Mapped[int] = mapped_column(
        ForeignKey("alert_rules.id", ondelete="CASCADE"), primary_key=True
    )
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    state: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = _loaded_at()


class AlertEvent(Base):
    """Aviso generado por una regla: la bandeja de la app y lo que se manda por Telegram.

    `date` es la sesión (o el día) en que se cumplió. Al borrar la regla el aviso se
    conserva con su texto.
    """

    __tablename__ = "alert_events"
    __table_args__ = (
        UniqueConstraint("rule_id", "instrument_id", "date", name="uq_alert_events_rule_day"),
        Index("ix_alert_events_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    rule_id: Mapped[int | None] = mapped_column(
        ForeignKey("alert_rules.id", ondelete="SET NULL"), index=True
    )
    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = _loaded_at()
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Datos point-in-time (fase 3, entregable 3.3) ----------------------------------------


class FundamentalsPit(Base):
    """Fundamentales como se conocían al presentar cada 10-K/10-Q (PLAN.md 3.3).

    Una fila por fecha de presentación: `state` es lo que la normalización daba con los hechos
    presentados hasta ese día (los valores originales, antes de cualquier reexpresión
    posterior). El backtesting usa la última fila anterior a cada fecha. `version` es la huella
    de la normalización con la que se calculó: si cambia, se recalcula.
    """

    __tablename__ = "fundamentals_pit"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    filed: Mapped[date] = mapped_column(Date, primary_key=True)
    version: Mapped[str] = mapped_column(String(80), nullable=False)
    period_end: Mapped[date | None] = mapped_column(Date)
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()


# --- Cotizaciones intradía de la lista ----------------------------------------------------


class AppSetting(Base):
    """Preferencias de la app que cambia el usuario y lee el worker (una fila por llave).

    `quote_interval_minutes`: cada cuánto se piden las cotizaciones de la lista en horario de
    mercado (0 = solo el cierre).
    """

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = _loaded_at()


class IntradayQuote(Base):
    """Última cotización de cada ticker de la lista durante la sesión.

    Es provisional: el cierre oficial entra a `prices_daily` con el job de precios y desde ese
    momento manda. `snapshot` es la foto de la lista recalculada con esta cotización como
    barra del día (mismo formato que `metrics_snapshot.metrics`).
    """

    __tablename__ = "intraday_quotes"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    quote_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    price: Mapped[float] = mapped_column(Double, nullable=False)
    open: Mapped[float | None] = mapped_column(Double)
    high: Mapped[float | None] = mapped_column(Double)
    low: Mapped[float | None] = mapped_column(Double)
    volume: Mapped[int | None] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    loaded_at: Mapped[datetime] = _loaded_at()


class IntradayBar(Base):
    """Barras de 15 minutos de los tickers de la lista (vistas Día y Semana).

    Llegan en la misma consulta que la cotización: cada actualización reescribe las de las
    últimas 5 sesiones, así que la barra en curso se completa en la siguiente. `ts` es el
    inicio de la barra; los precios no se ajustan.
    """

    __tablename__ = "intraday_bars"

    instrument_id: Mapped[int] = mapped_column(
        ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    open: Mapped[float | None] = mapped_column(Double)
    high: Mapped[float | None] = mapped_column(Double)
    low: Mapped[float | None] = mapped_column(Double)
    close: Mapped[float] = mapped_column(Double, nullable=False)
    volume: Mapped[int | None] = mapped_column(BigInteger)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    loaded_at: Mapped[datetime] = _loaded_at()
