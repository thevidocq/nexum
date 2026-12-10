"""Cases: alarms of one organization grouped by correlation (duplicates of one detection, or steps of one attack
chain sharing an account or a host), investigated and decided together."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk

CASE_REASONS = ("duplicate", "chain", "manual")


class Case(Base):
    """A group of alarms. `reason`: duplicate (same detection on the same entities), chain (different detections
    sharing an account or a host), manual (formed or changed by an analyst). The alarms point to it (`case_id`)."""

    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("reason IN ('duplicate', 'chain', 'manual')", name="reason"),
        CheckConstraint("severity IN ('critical', 'high', 'medium', 'low')", name="severity"),
        Index("ix_cases_tenant_updated", "tenant_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    number: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)  # shown as C-<number>
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    shared: Mapped[str | None] = mapped_column(String(300))  # the entity value that joined the alarms
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    alarm_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
