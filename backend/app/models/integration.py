"""Integrations of an organization: instances of the shared integration plugins (ticketing, EDR, identity), as in
Mentis (`plugins/`, contract in app.connectors.contract)."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at, updated_at, uuid_pk


class Integration(Base):
    """An instance of an integration plugin configured for one organization (e.g. its ServiceNow).

    Read-only by contract. Secrets (passwords, API keys, client secrets) are one encrypted JSON object and never
    leave the API in clear text.
    """

    __tablename__ = "integrations"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("organizations.id", ondelete="CASCADE"),
                                                       nullable=False, index=True)
    plugin: Mapped[str] = mapped_column(String(64), nullable=False)  # entry point name, e.g. "servicenow"
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Whether it answers (app/integrations/health.py).
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PlatformSetting(Base):
    """A platform-wide setting of the Super Admin, by key (e.g. `integrations`: enabled plugins, private
    addresses)."""

    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
