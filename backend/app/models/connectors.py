"""Connectors, their runtime state, and the integration log (runs, errors, quarantine)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk

SEVERITIES = ("critical", "high", "medium", "low")
HEALTH = ("unknown", "healthy", "degraded", "failing", "disabled")


class Connector(Base):
    __tablename__ = "connectors"
    __table_args__ = (
        CheckConstraint("min_severity IN ('critical', 'high', 'medium', 'low')", name="min_severity"),
        CheckConstraint("poll_interval_s BETWEEN 15 AND 86400", name="poll_interval"),
        CheckConstraint("initial_lookback_hours BETWEEN 0 AND 720", name="lookback"),
        Index("uq_connectors_tenant_name", "tenant_id", text("lower(name)"), unique=True),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    # An organization with connectors cannot be deleted (its alarms would lose their owner).
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"),
                                                   nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Reads the source simulator instead of the vendor (needs NEXUM_SIMULATOR_ENABLED). Set only by the CLI.
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # Non-secret settings, validated by the plugin's field definitions.
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Secret settings, one encrypted JSON object. Never returned by the API.
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    poll_interval_s: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    min_severity: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    # Source severity -> Nexum severity.
    severity_map: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    import_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    initial_lookback_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ConnectorState(Base):
    """Runtime state, written by workers: cursor, health, circuit breaker."""

    __tablename__ = "connector_state"
    __table_args__ = (
        CheckConstraint("health IN ('unknown', 'healthy', 'degraded', 'failing', 'disabled')", name="health"),
    )

    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id", ondelete="CASCADE"),
                                                    primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    cursor: Mapped[str | None] = mapped_column(String(200))
    read_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # where the first run started
    # Records deleted by a purge that the next runs read again: their id, with the change they had (app/services/purge.py)
    purged: Mapped[dict | None] = mapped_column(JSONB)
    health: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    circuit_open_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(40))
    last_error_message: Mapped[str | None] = mapped_column(String(500))
    last_ingestion_lag_ms: Mapped[int | None] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = updated_at()


class ConnectorRun(Base):
    __tablename__ = "connector_runs"
    __table_args__ = (
        CheckConstraint("kind IN ('fetch', 'sync', 'test')", name="kind"),
        CheckConstraint("status IN ('running', 'succeeded', 'partial', 'failed', 'skipped')", name="status"),
        Index("ix_connector_runs_connector_started", "connector_id", "started_at"),
        Index("ix_connector_runs_started", "started_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id", ondelete="CASCADE"),
                                                    nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="fetch")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    filtered: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quarantined: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cursor_before: Mapped[str | None] = mapped_column(String(200))
    cursor_after: Mapped[str | None] = mapped_column(String(200))
    http_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rate_limited: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ingestion_lag_ms: Mapped[int | None] = mapped_column(BigInteger)
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(500))


class ConnectorError(Base):
    __tablename__ = "connector_errors"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connector_runs.id", ondelete="CASCADE"),
                                              nullable=False, index=True)
    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id", ondelete="CASCADE"),
                                                    nullable=False, index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    operation: Mapped[str] = mapped_column(String(60), nullable=False)
    endpoint: Mapped[str | None] = mapped_column(String(300))
    http_status: Mapped[int | None] = mapped_column(Integer)
    vendor_code: Mapped[str | None] = mapped_column(String(100))
    error_code: Mapped[str] = mapped_column(String(40), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    will_retry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    message: Mapped[str | None] = mapped_column(String(500))


class IngestQuarantine(Base):
    """Source records that could not be normalised, kept for inspection instead of being dropped."""

    __tablename__ = "ingest_quarantine"
    __table_args__ = (UniqueConstraint("connector_id", "record_key", name="uq_quarantine_record"),
                      Index("ix_quarantine_run", "run_id"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id", ondelete="CASCADE"),
                                                    nullable=False, index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("connector_runs.id", ondelete="SET NULL"))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    external_id: Mapped[str | None] = mapped_column(String(200))
    error: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSONB)
    # One row per bad record: its external id, else a hash of its payload. Read again (overlap, a source that keeps
    # returning it), it counts one more occurrence instead of a new row.
    record_key: Mapped[str] = mapped_column(String(220), nullable=False)
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
