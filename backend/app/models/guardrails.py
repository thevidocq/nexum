"""When a guardrail intervened: which one, on which alarm. Append-only for the application, purged with age."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, uuid_pk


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
    guardrail: Mapped[str] = mapped_column(String(40), nullable=False)  # its key in app/guardrails/catalog.py
    detail: Mapped[str | None] = mapped_column(String(200))             # what it stopped: a value, a table, a percentage
    created_at: Mapped[datetime] = created_at()
