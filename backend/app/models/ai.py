"""AI analysis: settings on three levels, language model providers, analysis runs and the request log."""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk

LEVELS = ("platform", "tenant", "organization")
PROVIDER_KINDS = ("anthropic", "openai", "azure_openai", "openai_compatible")
MODES = ("mentis", "llm", "hybrid")
RUN_STATES = ("queued", "running", "succeeded", "failed")


class AiSettings(Base):
    """The sections a level customizes (absent section = inherited). One row per level and owner.

    Platform row: tenant_id NULL (platform scope only). Tenant row: organization_id NULL.
    """

    __tablename__ = "ai_settings"
    __table_args__ = (
        CheckConstraint("level IN ('platform', 'tenant', 'organization')", name="level"),
        CheckConstraint("(level = 'platform') = (tenant_id IS NULL)", name="platform_owner"),
        CheckConstraint("(level = 'organization') = (organization_id IS NOT NULL)", name="organization_owner"),
        Index("uq_ai_settings_owner", text("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
              text("coalesce(organization_id, '00000000-0000-0000-0000-000000000000'::uuid)"), unique=True),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    level: Mapped[str] = mapped_column(String(16), nullable=False)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                        index=True)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    # {"mode": {...}, "mentis": {...}, "automatic": {...}, "data": {...}, "limits": {...}, "enforced": {...}}
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Mentis API key of this level, encrypted; never returned.
    mentis_key_enc: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = updated_at()


class LlmProvider(Base):
    """A language model connection. tenant_id NULL: a platform provider, usable by every tenant when shared."""

    __tablename__ = "llm_providers"
    __table_args__ = (
        CheckConstraint("kind IN ('anthropic', 'openai', 'azure_openai', 'openai_compatible')", name="kind"),
        Index("uq_llm_providers_owner_name", text("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
              text("lower(name)"), unique=True),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                        index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    endpoint: Mapped[str | None] = mapped_column(String(300))
    api_version: Mapped[str | None] = mapped_column(String(40))
    context_window: Mapped[int] = mapped_column(Integer, nullable=False, default=128000)
    api_key_enc: Mapped[str | None] = mapped_column(Text)
    # Platform providers only: offered to tenants (their key stays hidden).
    shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class AiRun(Base):
    """One AI analysis of an alarm, or one question about it: what was asked, by whom, how it went, the result."""

    __tablename__ = "ai_runs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
        CheckConstraint("mode IN ('mentis', 'llm', 'hybrid')", name="mode"),
        CheckConstraint("trigger IN ('manual', 'automatic')", name="trigger"),
        CheckConstraint("kind IN ('analysis', 'question', 'investigation')", name="kind"),
        CheckConstraint("(kind <> 'question' OR question IS NOT NULL) AND (kind <> 'analysis' OR question IS NULL)",
                        name="question"),
        CheckConstraint("review_state IN ('awaiting', 'needs_analyst', 'approved', 'rejected')", name="review_state"),
        Index("ix_ai_runs_review", "tenant_id", "kind", "review_state", "created_at"),
        Index("ix_ai_runs_alarm", "alarm_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"),
                                                       nullable=False)
    alarm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("alarms.id", ondelete="CASCADE"),
                                                nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), nullable=False)
    # "analysis": the triage of the alarm (result: the analysis fields); "question": an analyst's question in the
    # alarm's AI assistant (result: {"answer", "mode", "steps"}); "investigation": the investigation agent (result:
    # {"verdict", "mode", "notes", "queries"}; its steps in investigation_steps).
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="analysis", server_default="analysis")
    question: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("llm_providers.id", ondelete="SET NULL"))
    model: Mapped[str | None] = mapped_column(String(120))
    # {"hypothesis", "evidence": [{"finding", "source"}], "proposed_outcome", "confidence", "recommendations",
    #  "steps": [{"tool", "summary"}], "single_pass": bool}
    result: Mapped[dict | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String(60))
    error_message: Mapped[str | None] = mapped_column(String(500))
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    requested_label: Mapped[str] = mapped_column(String(254), nullable=False)
    created_at: Mapped[datetime] = created_at()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Investigations only: the analyst's review of the proposed verdict. "awaiting" (a verdict to approve),
    # "needs_analyst" (low confidence, no outcome, or the agent failed), "approved", "rejected".
    review_state: Mapped[str | None] = mapped_column(String(16))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_label: Mapped[str | None] = mapped_column(String(254))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_reason: Mapped[str | None] = mapped_column(Text)
    # The source update as approved (the proposal, or the analyst's edit): {"comment", "tags", "edited"}.
    approved_update: Mapped[dict | None] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")


class AiRequest(Base):
    """Every request to a language model or to Mentis (append-only for the application role)."""

    __tablename__ = "ai_requests"
    __table_args__ = (
        CheckConstraint("service IN ('llm', 'mentis')", name="service"),
        Index("ix_ai_requests_tenant_time", "tenant_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    service: Mapped[str] = mapped_column(String(8), nullable=False)
    provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    model: Mapped[str | None] = mapped_column(String(120))
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = created_at()


class AiRunFeedback(Base):
    """An analyst's judgement of one AI reply: helpful (1) or not helpful (-1). One per analyst and reply; taking
    it back deletes the row."""

    __tablename__ = "ai_run_feedback"
    __table_args__ = (
        CheckConstraint("value IN (-1, 1)", name="value"),
        UniqueConstraint("run_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_runs.id", ondelete="CASCADE"),
                                              nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                               nullable=False)
    value: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
