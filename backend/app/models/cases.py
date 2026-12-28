"""Cases: the alarms of one organization that belong to one threat (the steps of one attack chain), grouped at
arrival by entity and time (app.cases.grouping) or linked by an investigation (app.cases.chains), confirmed by the
analyst's approval, with their duplicates."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk

CASE_REASONS = ("chain", "manual", "grouping")
CASE_STATUSES = ("to_verify", "confirmed")


class Case(Base):
    """A group of alarms. `reason`: grouping (at arrival), chain (linked by the investigation), manual (changed by an
    analyst). `status`: to_verify until the analyst approves its verdict, then confirmed.
    `main_alarm_id`: the alarm its verdict is about, the most serious threat found (before a verdict, the first one); its
    runs are those with its `case_id` (app.models.ai). `subjects`: the
    entities the case is named after (accounts first, then hosts), shown as "Alarms correlated on <subjects>".
    The alarms point to it (`case_id`)."""

    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("reason IN ('duplicate', 'chain', 'manual', 'grouping')", name="reason"),
        CheckConstraint("status IN ('to_verify', 'confirmed')", name="status"),
        CheckConstraint("severity IN ('critical', 'high', 'medium', 'low')", name="severity"),
        Index("ix_cases_tenant_updated", "tenant_id", "updated_at"),
        Index("ix_cases_main_alarm", "main_alarm_id", postgresql_where="main_alarm_id IS NOT NULL"),
        Index("ix_cases_owner", "owner_id", postgresql_where="owner_id IS NOT NULL"),
        Index("ix_cases_continues", "continues_case_id", postgresql_where="continues_case_id IS NOT NULL"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    number: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)  # shown as CASE-<number>
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    main_alarm_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="SET NULL", use_alter=True, name="fk_cases_main_alarm_id_alarms"))
    # Who is in charge of it, where it stands and how it ended: its own, and its open alarms have the same (app.cases.charge,
    # the only writer). `state`: as an alarm's (app.domain.alarm_states), closed when none of its alarms is open.
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="new", server_default="new")
    outcome: Mapped[str | None] = mapped_column(String(32))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    name: Mapped[str | None] = mapped_column(String(200))  # given by the analyst; none: named after its subjects
    title: Mapped[str] = mapped_column(String(500), nullable=False)  # the name, or its English form, for logs and audit
    subjects: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    shared: Mapped[str | None] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    alarm_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="confirmed", server_default="confirmed")
    # The event window of its alarms (duplicates excluded): the grouping's idle time and age are measured on it.
    first_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The closed, old or full case this one continues ("continues CASE-n").
    continues_case_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cases.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class CaseExclusion(Base):
    """An alarm taken out of a case (by the investigation's approved verdict or by an analyst): it never rejoins
    that case automatically; an analyst may add it back by hand."""

    __tablename__ = "case_exclusions"
    __table_args__ = (UniqueConstraint("case_id", "alarm_id", name="uq_case_exclusions_case_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False)
    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"),
                                               nullable=False)
    alarm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="CASCADE"),
                                                nullable=False, index=True)
    by_label: Mapped[str] = mapped_column(String(254), nullable=False)
    created_at: Mapped[datetime] = created_at()


class CaseMergeProposal(Base):
    """An alarm matched two open cases: it joined `case_id`, and merging `other_case_id` into it is proposed to the
    analyst. Cases are never merged automatically."""

    __tablename__ = "case_merge_proposals"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'merged', 'dismissed')", name="status"),
        Index("uq_case_merge_open", "case_id", "other_case_id", unique=True, postgresql_where="status = 'open'"),
        Index("ix_case_merge_case", "case_id", postgresql_where="case_id IS NOT NULL"),
        Index("ix_case_merge_alarm", "alarm_id", postgresql_where="alarm_id IS NOT NULL"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False)
    case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"),
                                               nullable=False)
    other_case_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"),
                                                     nullable=False, index=True)
    alarm_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    decided_label: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
