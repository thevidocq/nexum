"""Transactional outbox: updates to send to a source, and SOAR playbooks to start, written in the same transaction
as the decision that causes them (docs/RELIABILITY.md, *Outbound sync*)."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, uuid_pk

OUTBOX_STATES = ("pending", "sending", "sent", "dead")


class OutboxItem(Base):
    """One update of a source incident. `pending` → (the relay queues it, a worker claims it) `sending` → `sent`;
    a transient failure goes back to `pending` with a later `next_attempt_at`; a permanent failure, or the last
    attempt, ends in `dead` (dead letter), from which an analyst can send it again. Items of one alarm are sent
    in order: one waits while an earlier one is not sent."""

    __tablename__ = "outbox"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'sending', 'sent', 'dead')", name="status"),
        CheckConstraint("kind IN ('source_update', 'playbook_run')", name="kind"),
        CheckConstraint("(kind = 'source_update' AND connector_id IS NOT NULL) OR "
                        "(kind = 'playbook_run' AND integration_id IS NOT NULL)", name="target"),
        Index("ix_outbox_due", "status", "next_attempt_at"),
        Index("ix_outbox_alarm", "alarm_id", "created_at"),
        Index("ix_outbox_integration", "integration_id", "status"),
        Index("ix_outbox_run", "run_id", postgresql_where="run_id IS NOT NULL"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    alarm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="CASCADE"),
                                                nullable=False)
    connector_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True),
                                                           ForeignKey("connectors.id", ondelete="CASCADE"))
    # playbook_run: the organization's SOAR integration that starts the playbook.
    integration_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True),
                                                             ForeignKey("integrations.id", ondelete="CASCADE"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_runs.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(24), nullable=False, default="source_update")
    # source_update: {"comment": str | None, "labels": [str]}
    # playbook_run: {"action": str, "args": {...}, "playbook_name": str, "context": {...}, "result": {...}}
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # when it went to the dead letter
    last_error_code: Mapped[str | None] = mapped_column(String(40))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_label: Mapped[str] = mapped_column(String(254), nullable=False)  # who approved it
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
