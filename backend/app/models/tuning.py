"""Detection tuning proposals: when analysts close many alarms of one rule as false positives, Nexum proposes an
exclusion for the rule, which an analyst accepts (and applies in the SIEM) or dismisses."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk

TUNING_STATES = ("open", "accepted", "dismissed")


class TuningProposal(Base):
    __tablename__ = "tuning_proposals"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'accepted', 'dismissed')", name="status"),
        # One open proposal per rule and organization.
        Index("uq_tuning_open", "organization_id", "connector_id", "rule_name", unique=True,
              postgresql_where="status = 'open'"),
        Index("ix_tuning_tenant", "tenant_id", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id", ondelete="CASCADE"),
                                                    nullable=False)
    rule_name: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    false_positives: Mapped[int] = mapped_column(Integer, nullable=False)
    window_days: Mapped[int] = mapped_column(Integer, nullable=False)
    alarm_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), nullable=False, default=list)
    # What the alarms have in common: [{"type": "account", "value": "svc-backup@...", "share": 1.0}, ...]
    common: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    query_language: Mapped[str | None] = mapped_column(String(16))
    exclusion: Mapped[str] = mapped_column(Text, nullable=False)   # the clause to add to the rule's query
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    drafted_by: Mapped[str] = mapped_column(String(16), nullable=False, default="rules")  # rules | model
    decided_label: Mapped[str | None] = mapped_column(String(254))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
