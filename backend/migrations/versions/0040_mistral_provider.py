"""Mistral among the kinds of language model provider.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-23 21:50:00
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0040'
down_revision: str | None = '0039'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = op.f('ck_llm_providers_kind')
BEFORE = "kind IN ('anthropic', 'openai', 'azure_openai', 'openai_compatible')"


def upgrade() -> None:
    op.drop_constraint(NAME, 'llm_providers', type_='check')
    op.create_check_constraint(NAME, 'llm_providers',
                               "kind IN ('anthropic', 'openai', 'mistral', 'azure_openai', 'openai_compatible')")


def downgrade() -> None:
    # Mistral answers the OpenAI requests too: its providers stay, as OpenAI-compatible endpoints.
    op.drop_constraint(NAME, 'llm_providers', type_='check')
    op.execute("UPDATE llm_providers SET kind = 'openai_compatible', "
               "endpoint = coalesce(endpoint, 'https://api.mistral.ai/v1') WHERE kind = 'mistral'")
    op.create_check_constraint(NAME, 'llm_providers', BEFORE)
