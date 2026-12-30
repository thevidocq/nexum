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
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk

LEVELS = ("platform", "tenant", "organization")
PROVIDER_KINDS = ("anthropic", "openai", "mistral", "azure_openai", "openai_compatible")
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
    # {"provider": {...}, "mentis": {...}, "automatic": {...}, "data": {...}, "limits": {...}, "enforced": {...}}
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Mentis API key of this level, encrypted; never returned.
    mentis_key_enc: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = updated_at()


class LlmProvider(Base):
    """A language model connection. tenant_id NULL: a platform provider, usable by every tenant when shared."""

    __tablename__ = "llm_providers"
    __table_args__ = (
        CheckConstraint("kind IN ('anthropic', 'openai', 'mistral', 'azure_openai', 'openai_compatible')", name="kind"),
        CheckConstraint("reasoning IN ('default', 'off', 'low', 'medium', 'high')", name="reasoning"),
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
    # The longest reply, the reasoning included; NULL: automatic, from the context window (app.ai.adapt.reply_limit)
    max_reply_tokens: Mapped[int | None] = mapped_column(Integer)
    # default | off | low | medium | high: how much the model reasons before answering (app.ai.providers.REASONING)
    reasoning: Mapped[str] = mapped_column(String(10), nullable=False, default="default", server_default="default")
    api_key_enc: Mapped[str | None] = mapped_column(Text)
    # Platform providers only: offered to tenants (their key stays hidden).
    shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PromptVersion(Base):
    """One version of a prompt, written by the platform (tenant_id NULL) or a tenant: append-only, only `active`
    changes (at most one per owner and prompt; none active: the text of the level above, else the release's original)."""

    __tablename__ = "prompt_versions"
    __table_args__ = (
        Index("uq_prompt_versions_number", text("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
              "key", "number", unique=True),
        Index("uq_prompt_versions_active", text("coalesce(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
              "key", unique=True, postgresql_where=text("active")),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                        index=True)
    key: Mapped[str] = mapped_column(String(60), nullable=False)  # app.ai.prompts.catalog
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # The text it replaced at the level above (its digest): when that changes, the page says so.
    base_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    author_label: Mapped[str] = mapped_column(String(254), nullable=False)
    created_at: Mapped[datetime] = created_at()


class AiRun(Base):
    """One AI analysis of an alarm, or one question about it: what was asked, by whom, how it went, the result."""

    __tablename__ = "ai_runs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
        # At most one queued or running run per alarm (migration 0029).
        # One at a time for an alarm, and one for a case: the case's run is about one of its alarms, which may have its own.
        Index("uq_ai_runs_one_active", "alarm_id", unique=True,
              postgresql_where="status IN ('queued', 'running') AND case_id IS NULL"),
        Index("uq_ai_runs_one_active_case", "case_id", unique=True,
              postgresql_where="status IN ('queued', 'running') AND case_id IS NOT NULL"),
        Index("ix_ai_runs_case", "case_id", "created_at", postgresql_where="case_id IS NOT NULL"),
        CheckConstraint("mode IN ('mentis', 'llm', 'hybrid')", name="mode"),
        CheckConstraint("trigger IN ('manual', 'automatic', 'case')", name="trigger"),
        CheckConstraint("kind IN ('analysis', 'question', 'investigation')", name="kind"),
        CheckConstraint("(kind <> 'question' OR question IS NOT NULL) AND (kind <> 'analysis' OR question IS NULL)",
                        name="question"),
        CheckConstraint("review_state IN ('awaiting', 'needs_analyst', 'approved', 'rejected', 'in_case', 'superseded')",
                        name="review_state"),
        Index("ix_ai_runs_review", "tenant_id", "kind", "review_state", "created_at"),
        Index("ix_ai_runs_alarm", "alarm_id", "created_at"),
        CheckConstraint("kind <> 'investigation' OR investigation_id IS NOT NULL", name="investigation"),
        Index("ix_ai_runs_case_run", "case_run_id", postgresql_where="case_run_id IS NOT NULL"),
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
    # Investigations: the investigation this run belongs to, i.e. its first run (that run's own id). An analyst's
    # follow-up (or a rejection investigated again) continues an investigation; starting again begins a new one.
    investigation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_runs.id", ondelete="CASCADE"), index=True)
    # The case it gives the verdict of; none: it is about its alarm alone (also an alarm of a case: decided with the case).
    case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("cases.id", ondelete="SET NULL"))
    # The investigation of a case this one is made for (app.cases.analyses): that run waits for it. And, on that run, how
    # many it waits for (None: not decided yet).
    case_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ai_runs.id", ondelete="SET NULL"))
    case_analyses: Mapped[int | None] = mapped_column(Integer)
    # It gives the verdict of a case from the investigations of its alarms: never what its alarm alone was found to be.
    of_case: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    provider_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("llm_providers.id", ondelete="SET NULL"))
    model: Mapped[str | None] = mapped_column(String(120))
    # The language model that answered: provider_id and model, and the provider's name as it was then (shown with
    # what the model wrote; a provider renamed or removed later does not change it).
    provider_name: Mapped[str | None] = mapped_column(String(80))
    # The prompts of this run: {"release": the originals' release, "custom": [{"key", "level", "version"}]}.
    prompts: Mapped[dict | None] = mapped_column(JSONB)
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
    # An automatic run over a usage limit: queued until then (app.ai.engine).
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Investigations only: the analyst's review of the proposed verdict. "awaiting" (a verdict to approve),
    # "needs_analyst" (low confidence, no outcome, or the agent failed), "approved", "rejected"; "in_case": made for the
    # case the alarm is in, whose verdict decides it (back to one of the first two when the alarm leaves the case);
    # "superseded": the verdict of a case whose main alarm left it.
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
