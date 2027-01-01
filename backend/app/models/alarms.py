"""Alarms, their entities and the append-only journal."""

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
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk


class Alarm(Base):
    __tablename__ = "alarms"
    __table_args__ = (
        UniqueConstraint("connector_id", "external_id"),
        CheckConstraint("severity IN ('critical', 'high', 'medium', 'low')", name="severity"),
        CheckConstraint("state IN ('new', 'in_series', 'acknowledged', 'waiting_organization', 'escalated', 'closed')",
                        name="state"),
        CheckConstraint("outcome IS NULL OR outcome IN ('true_positive_malicious', 'true_positive_authorized', "
                        "'benign', 'false_positive', 'duplicate')", name="outcome"),
        CheckConstraint("case_status IS NULL OR case_status IN ('to_verify', 'confirmed')", name="case_status"),
        Index("ix_alarms_follows_case", "follows_case_id", postgresql_where="follows_case_id IS NOT NULL"),
        # The alarms the grouping has not looked at yet (migration 0028).
        Index("ix_alarms_grouping_pending", "created_at", postgresql_where="grouping_checked_at IS NULL"),
        # A closed alarm always has an outcome; an open one never does.
        CheckConstraint("(state = 'closed') = (outcome IS NOT NULL)", name="closed_has_outcome"),
        # Queue: open alarms by priority, newest first.
        Index("ix_alarms_queue", "tenant_id", "state", "severity_rank", "created_at"),
        Index("ix_alarms_organization", "tenant_id", "organization_id", "created_at"),
        # The whole queue, and what arrived lately (migration 0055).
        Index("ix_alarms_severity", "tenant_id", text("severity_rank DESC"), text("created_at DESC"), text("id DESC"),
              postgresql_where="duplicate_of IS NULL"),
        Index("ix_alarms_created", "tenant_id", "created_at"),
        # The search (`search_alarms`, migration 0055).
        Index("ix_alarms_reference", "tenant_id", "external_ref"),
        Index("ix_alarms_external_id", "tenant_id", "external_id"),
        Index("ix_alarms_title_search", "title", postgresql_using="gin", postgresql_ops={"title": "gin_trgm_ops"}),
        Index("ix_alarms_owner", "tenant_id", "owner_id", "state"),
        Index("ix_alarms_stalled", "tenant_id", "owner_active_at"),
        Index("ix_alarms_closed_at", "tenant_id", "closed_at"),
        # The queue's time range: when the source detected it, or when Nexum received it (migration 0034).
        Index("ix_alarms_detected", "tenant_id", text("coalesce(source_created_at, created_at)")),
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
    # The severity mapped from the source, when a rule of the organization raised it.
    base_severity: Mapped[str | None] = mapped_column(String(16))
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
    # The alarm this one repeats. Set at ingestion on an open alarm (app.cases.duplicates: same detection, all
    # the same entities, within 24 hours), which then is `in_series`: it is closed as a duplicate when the alarm it repeats is
    # closed, or its verdict approved. On a closed alarm it is the analyst's or the approval's decision.
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="SET NULL"),
                                                           index=True)
    # The case the alarm belongs to (app.cases), if any, and its role in the case's chain (from the investigation).
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("cases.id", ondelete="SET NULL"),
                                                      index=True)
    # In no case, the closed, old or full one it would have joined: a case needs two alarms (app.cases.grouping).
    follows_case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("cases.id", ondelete="SET NULL"))
    case_role: Mapped[str | None] = mapped_column(String(500))
    # In its case: `to_verify` (grouped at arrival or linked by an investigation, not yet approved) or `confirmed`
    # (approved by the analyst, or added by hand).
    case_status: Mapped[str | None] = mapped_column(String(16))
    # When the grouping at arrival looked at the alarm (app.cases.grouping); None: not yet.
    grouping_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Last time the owner acted on it (take, assign, state change, note, verdict review): the stalled-ownership signal.
    owner_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    first_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # The original event, up to 1 MB: read only by who asks for it (select(Alarm.raw)).
    raw: Mapped[dict | None] = mapped_column(JSONB, deferred=True)

    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


_LOWERED = "lower(trim(both from value))"
KEY_FULL = (rf"CASE WHEN type IN ('account', 'user') THEN regexp_replace({_LOWERED}, '^.*\\', '') "
            f"ELSE {_LOWERED} END")
KEY_SHORT = (f"CASE WHEN type IN ('account', 'user') THEN split_part({KEY_FULL}, '@', 1) "
             rf"WHEN type IN ('host', 'device') AND {_LOWERED} !~ '^([0-9.]+|.*\:.*)$' "
             f"THEN split_part({_LOWERED}, '.', 1) END")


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
    # The matching keys of the value, as app.cases.keys computes them (migration 0043).
    key_full: Mapped[str | None] = mapped_column(Text, Computed(KEY_FULL, persisted=True), index=True, deferred=True)
    key_short: Mapped[str | None] = mapped_column(Text, Computed(KEY_SHORT, persisted=True), index=True, deferred=True)

    __table_args__ = (
        Index("ix_alarm_entities_lookup", "tenant_id", "type", "value"),
        Index("ix_alarm_entities_search", "value", postgresql_using="gin", postgresql_ops={"value": "gin_trgm_ops"}),
    )


class JournalEntry(Base):
    """Append-only: the application role can insert and read, never update or delete."""

    __tablename__ = "journal_entries"
    __table_args__ = (
        CheckConstraint("type IN ('note', 'action', 'organization_communication', 'state_change', 'assignment', "
                        "'enrichment', 'mentis', 'ingestion', 'sync')", name="type"),
        Index("ix_journal_alarm_created", "alarm_id", "created_at"),
        Index("ix_journal_refers_to", "refers_to", postgresql_where="refers_to IS NOT NULL"),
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
    # The order of writing: created_at is the transaction's start, shared by the entries written together.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=False), nullable=False)


class IdempotencyKey(Base):
    """Result of a creating request, replayed when the client resends the same Idempotency-Key (24 h)."""

    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                               primary_key=True)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"))
    request: Mapped[str] = mapped_column(String(200), nullable=False)  # app/services/idempotency.py, signature
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    response: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(),
                                                 index=True)
