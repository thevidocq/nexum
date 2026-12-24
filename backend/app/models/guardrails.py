"""The rules an organization adds to its guardrails, and when a guardrail intervened (append-only for the application,
purged with age)."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk


class GuardrailRule(Base):
    """When every condition holds on an alarm, the actions apply (app/guardrails/rules.py)."""

    __tablename__ = "guardrail_rules"
    __table_args__ = (Index("uq_guardrail_rules_name", "organization_id", text("lower(name)"), unique=True),)

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    conditions: Mapped[list] = mapped_column(JSONB, nullable=False)  # [{field, op, values}]
    actions: Mapped[list] = mapped_column(JSONB, nullable=False)     # [{type, value?}]
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class GuardrailEvent(Base):
    __tablename__ = "guardrail_events"
    __table_args__ = (
        Index("ix_guardrail_events_organization", "organization_id", "created_at"),
        Index("ix_guardrail_events_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    alarm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="CASCADE"),
                                                nullable=False, index=True)
    guardrail: Mapped[str] = mapped_column(String(40), nullable=False)  # its key in app/guardrails/catalog.py, or "rule"
    rule_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True),
                                                      ForeignKey("guardrail_rules.id", ondelete="CASCADE"), index=True)
    detail: Mapped[str | None] = mapped_column(String(200))             # what it stopped: a value, a table, a percentage
    created_at: Mapped[datetime] = created_at()
