"""The investigation's trace: one row per step of an investigation run (ai_runs, kind 'investigation')."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, uuid_pk

STEP_KINDS = ("request", "triage", "plan", "query", "context", "lookup", "related", "verdict")
STEP_STATES = ("ok", "held", "dismissed", "refused", "failed")


class InvestigationStep(Base):
    """A step as it happened: the analyst's follow-up request, the first-stage classification (triage), the
    agent's plan, a query on the source (text, window, tables, rows, a bounded sample, link to the source; the
    screening's queries are marked), Mentis context, related alarms, the verdict. `seq` numbers the steps of one
    run from 1; the verdict's evidence cites them. A held query waits for an analyst, who runs it ('ok') or
    dismisses it ('dismissed'). A consultation of Mentis is 'running' while Nexum waits for the answer; a run that
    ends meanwhile closes it as 'failed'."""

    __tablename__ = "investigation_steps"
    __table_args__ = (
        CheckConstraint("kind IN ('request', 'triage', 'plan', 'query', 'context', 'lookup', 'related', 'verdict', "
                        "'analysis')",
                        name="kind"),
        CheckConstraint("status IN ('ok', 'running', 'held', 'dismissed', 'refused', 'failed')", name="status"),
        UniqueConstraint("run_id", "seq"),
        Index("ix_investigation_steps_alarm", "alarm_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_runs.id", ondelete="CASCADE"),
                                              nullable=False)
    alarm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="CASCADE"),
                                                nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ok")
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
