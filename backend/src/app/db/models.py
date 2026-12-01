"""Modelo de datos del MVP (PLAN.md 3.2).

Convenciones:
- `double precision` (float) para datos de mercado y métricas.
- Cada registro de datos externos guarda su `source` y `loaded_at`.
- Las llaves naturales permiten upsert idempotente (PLAN.md 3.1).
"""

from datetime import date, datetime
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
    """Scores de calidad por año fiscal (PLAN.md 1.8): `piotroski` y `altman_z`.

    `details` guarda los criterios (Piotroski) o los componentes, el modelo y la zona (Altman),
    y el motivo si el valor es N/A. La Z de Altman usa el precio al cierre del año fiscal.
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
