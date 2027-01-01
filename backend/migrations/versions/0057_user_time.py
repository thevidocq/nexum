"""How a user reads dates and times: the time zone ("auto": that of the browser) and the clock (24 or 12 hours).

Revision ID: 0057
Revises: 0056
Create Date: 2027-01-01 21:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0057'
down_revision: str | None = '0056'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("time_zone", sa.String(64), nullable=False, server_default="auto"))
    op.add_column("users", sa.Column("hour_format", sa.String(3), nullable=False, server_default="24h"))
    op.create_check_constraint(op.f("ck_users_hour_format"), "users", "hour_format IN ('24h', '12h')")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_users_hour_format"), "users", type_="check")
    op.drop_column("users", "hour_format")
    op.drop_column("users", "time_zone")
