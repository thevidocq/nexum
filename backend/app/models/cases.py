"""Cases: the alarms of one organization that belong to one threat (the steps of one attack chain), reconstructed
by the investigation agent among candidates Nexum prepares (app.cases.chains), with their duplicates."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk

CASE_REASONS = ("chain", "manual")


class Case(Base):
    """A group of alarms. `reason`: chain (reconstructed by the investigation), manual (changed by an analyst).
    `lead_alarm_id`: the alarm whose investigation built the case; its verdict is the case's. `subjects`: the
    entities the case is named after (accounts first, then hosts), shown as "Alarms correlated on <subjects>".
    The alarms point to it (`case_id`)."""

    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("reason IN ('duplicate', 'chain', 'manual')", name="reason"),
        CheckConstraint("severity IN ('critical', 'high', 'medium', 'low')", name="severity"),
        Index("ix_cases_tenant_updated", "tenant_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    number: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)  # shown as CASE-<number>
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    lead_alarm_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="SET NULL", use_alter=True, name="fk_cases_lead_alarm_id_alarms"))
    title: Mapped[str] = mapped_column(String(500), nullable=False)  # English form of the name, for logs and audit
    subjects: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    shared: Mapped[str | None] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    alarm_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
