"""The schema of a source as Nexum last read it: the tables a query can read, their columns, which receive data."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SourceSchema(Base):
    """One row per queryable connector, refreshed daily (app.investigation.schema). A failed refresh keeps the
    last tables and records the error."""

    __tablename__ = "source_schemas"
    __table_args__ = (CheckConstraint("status IN ('ok', 'failed')", name="status"),)

    connector_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("connectors.id", ondelete="CASCADE"),
                                                    primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    # [{"name": str, "columns": [[name, type], ...], "has_data": bool}]
    tables: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ok")
    refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # last successful read
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
