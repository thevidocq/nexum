"""Alarms, their entities, the append-only journal and the append-only analyses."""

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk

STATES = ("new", "acknowledged", "in_progress", "waiting_organization", "escalated", "closed")
OUTCOMES = ("true_positive_malicious", "true_positive_authorized", "benign", "false_positive", "duplicate")


class Alarm(Base):
    __tablename__ = "alarms"
    __table_args__ = (
        UniqueConstraint("connector_id", "external_id"),
        CheckConstraint("severity IN ('critical', 'high', 'medium', 'low')", name="severity"),
        CheckConstraint("state IN ('new', 'acknowledged', 'in_progress', 'waiting_organization', 'escalated', 'closed')",
                        name="state"),
        CheckConstraint("outcome IS NULL OR outcome IN ('true_positive_malicious', 'true_positive_authorized', "
                        "'benign', 'false_positive', 'duplicate')", name="outcome"),
        # A closed alarm always has an outcome; an open one never does.
        CheckConstraint("(state = 'closed') = (outcome IS NOT NULL)", name="closed_has_outcome"),
        # Queue: open alarms by priority, newest first.
        Index("ix_alarms_queue", "tenant_id", "state", "severity_rank", "created_at"),
        Index("ix_alarms_organization", "tenant_id", "organization_id", "created_at"),
        Index("ix_alarms_owner", "tenant_id", "owner_id", "state"),
        Index("ix_alarms_closed_at", "tenant_id", "closed_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"),
                                                   nullable=False)
    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id", ondelete="RESTRICT"),
                                                    nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    external_ref: Mapped[str | None] = mapped_column(String(100))  # what the source shows, e.g. incident number
    external_url: Mapped[str | None] = mapped_column(String(1000))

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    severity_rank: Mapped[int] = mapped_column(SmallInteger, Computed(
        "CASE severity WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END", persisted=True))
    source_severity: Mapped[str | None] = mapped_column(String(40))
    source_status: Mapped[str | None] = mapped_column(String(40))
    rule_name: Mapped[str | None] = mapped_column(String(300))
    mitre_tactics: Mapped[list[str]] = mapped_column(ARRAY(String(60)), nullable=False, default=list)
    mitre_techniques: Mapped[list[str]] = mapped_column(ARRAY(String(20)), nullable=False, default=list)
    products: Mapped[list[str]] = mapped_column(ARRAY(String(120)), nullable=False, default=list)

    state: Mapped[str] = mapped_column(String(24), nullable=False, default="new")
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    outcome: Mapped[str | None] = mapped_column(String(32))
    # The alarm this one repeats. Set at ingestion on an open alarm (app.cases.duplicates: same detection, same
    # entity, within 24 hours), it is a proposal: the alarm is closed as a duplicate when the verdict of the alarm it
    # repeats is approved. On a closed alarm it is the analyst's or the approval's decision.
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="SET NULL"),
                                                           index=True)
    # The case the alarm belongs to (app.cases), if any, and its role in the case's chain (from the investigation).
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("cases.id", ondelete="SET NULL"),
                                                      index=True)
    case_role: Mapped[str | None] = mapped_column(String(500))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    first_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    raw: Mapped[dict | None] = mapped_column(JSONB)

    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class AlarmEntity(Base):
    __tablename__ = "alarm_entities"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False)
    alarm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="CASCADE"),
                                                nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[str] = mapped_column(String(1000), nullable=False)
    details: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (Index("ix_alarm_entities_lookup", "tenant_id", "type", "value"),)


class JournalEntry(Base):
    """Append-only: the application role can insert and read, never update or delete."""

    __tablename__ = "journal_entries"
    __table_args__ = (
        CheckConstraint("type IN ('note', 'action', 'organization_communication', 'state_change', 'assignment', "
                        "'enrichment', 'mentis', 'ingestion', 'sync')", name="type"),
        Index("ix_journal_alarm_created", "alarm_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False)
    alarm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="CASCADE"),
                                                nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    author_label: Mapped[str] = mapped_column(String(254), nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    organization_visible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sync_to_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    refers_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("journal_entries.id",
                                                                                      ondelete="SET NULL"))
    details: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Analysis(Base):
    """An analyst's analysis of an alarm. Never changed: the analyst adds a new analysis, which may carry a note
    (for example that it replaces an earlier one). The newest analysis is the current assessment."""

    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint("proposed_outcome IS NULL OR proposed_outcome IN ('true_positive_malicious', "
                        "'true_positive_authorized', 'benign', 'false_positive', 'duplicate')", name="proposed_outcome"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False)
    alarm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="CASCADE"),
                                                nullable=False, index=True)
    hypothesis: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[str | None] = mapped_column(Text)
    impact: Mapped[str | None] = mapped_column(Text)
    recommendations: Mapped[str | None] = mapped_column(Text)
    proposed_outcome: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    author_label: Mapped[str] = mapped_column(String(254), nullable=False)
    created_at: Mapped[datetime] = created_at()


class IdempotencyKey(Base):
    """Result of a creating request, replayed when the client resends the same Idempotency-Key (24 h)."""

    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                               primary_key=True)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"))
    request: Mapped[str] = mapped_column(String(200), nullable=False)  # method + route, to refuse a key reused elsewhere
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(),
                                                 index=True)
