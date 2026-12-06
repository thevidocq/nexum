"""Alarm core: connectors and their state, integration log, alarms, entities, journal, analyses, idempotency keys.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06 08:10:50.610978
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from migrations.helpers import enable_tenant_rls, grant_app_role

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('connectors',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('type', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('secrets_enc', sa.Text(), nullable=True),
    sa.Column('poll_interval_s', sa.Integer(), nullable=False),
    sa.Column('min_severity', sa.String(length=16), nullable=False),
    sa.Column('severity_map', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('import_closed', sa.Boolean(), nullable=False),
    sa.Column('initial_lookback_hours', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("min_severity IN ('critical', 'high', 'medium', 'low')", name=op.f('ck_connectors_min_severity')),
    sa.CheckConstraint('initial_lookback_hours BETWEEN 0 AND 720', name=op.f('ck_connectors_lookback')),
    sa.CheckConstraint('poll_interval_s BETWEEN 15 AND 86400', name=op.f('ck_connectors_poll_interval')),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], name=op.f('fk_connectors_customer_id_customers'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_connectors_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_connectors'))
    )
    op.create_index(op.f('ix_connectors_customer_id'), 'connectors', ['customer_id'], unique=False)
    op.create_index(op.f('ix_connectors_tenant_id'), 'connectors', ['tenant_id'], unique=False)
    op.create_index('uq_connectors_tenant_name', 'connectors', ['tenant_id', sa.literal_column('lower(name)')], unique=True)
    op.create_table('idempotency_keys',
    sa.Column('key', sa.String(length=80), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=True),
    sa.Column('request', sa.String(length=200), nullable=False),
    sa.Column('status_code', sa.Integer(), nullable=False),
    sa.Column('response', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_idempotency_keys_tenant_id_tenants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_idempotency_keys_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('key', 'user_id', name=op.f('pk_idempotency_keys'))
    )
    op.create_index(op.f('ix_idempotency_keys_created_at'), 'idempotency_keys', ['created_at'], unique=False)
    op.create_table('alarms',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('customer_id', sa.UUID(), nullable=False),
    sa.Column('connector_id', sa.UUID(), nullable=False),
    sa.Column('source_type', sa.String(length=40), nullable=False),
    sa.Column('external_id', sa.String(length=200), nullable=False),
    sa.Column('external_ref', sa.String(length=100), nullable=True),
    sa.Column('external_url', sa.String(length=1000), nullable=True),
    sa.Column('title', sa.String(length=500), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('severity', sa.String(length=16), nullable=False),
    sa.Column('severity_rank', sa.SmallInteger(), sa.Computed("CASE severity WHEN 'critical' THEN 4 WHEN 'high' THEN 3 WHEN 'medium' THEN 2 ELSE 1 END", persisted=True), nullable=False),
    sa.Column('source_severity', sa.String(length=40), nullable=True),
    sa.Column('source_status', sa.String(length=40), nullable=True),
    sa.Column('rule_name', sa.String(length=300), nullable=True),
    sa.Column('mitre_tactics', sa.ARRAY(sa.String(length=60)), nullable=False),
    sa.Column('mitre_techniques', sa.ARRAY(sa.String(length=20)), nullable=False),
    sa.Column('products', sa.ARRAY(sa.String(length=120)), nullable=False),
    sa.Column('state', sa.String(length=24), nullable=False),
    sa.Column('owner_id', sa.UUID(), nullable=True),
    sa.Column('outcome', sa.String(length=32), nullable=True),
    sa.Column('duplicate_of', sa.UUID(), nullable=True),
    sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('first_event_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_event_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('source_created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('source_updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('content_hash', sa.String(length=64), nullable=False),
    sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(state = 'closed') = (outcome IS NOT NULL)", name=op.f('ck_alarms_closed_has_outcome')),
    sa.CheckConstraint("outcome IS NULL OR outcome IN ('true_positive_malicious', 'true_positive_authorized', 'benign', 'false_positive', 'duplicate')", name=op.f('ck_alarms_outcome')),
    sa.CheckConstraint("severity IN ('critical', 'high', 'medium', 'low')", name=op.f('ck_alarms_severity')),
    sa.CheckConstraint("state IN ('new', 'acknowledged', 'in_progress', 'waiting_customer', 'escalated', 'closed')", name=op.f('ck_alarms_state')),
    sa.ForeignKeyConstraint(['connector_id'], ['connectors.id'], name=op.f('fk_alarms_connector_id_connectors'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['customer_id'], ['customers.id'], name=op.f('fk_alarms_customer_id_customers'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['duplicate_of'], ['alarms.id'], name=op.f('fk_alarms_duplicate_of_alarms'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_alarms_owner_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_alarms_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alarms')),
    sa.UniqueConstraint('connector_id', 'external_id', name=op.f('uq_alarms_connector_id_external_id'))
    )
    op.create_index('ix_alarms_closed_at', 'alarms', ['tenant_id', 'closed_at'], unique=False)
    op.create_index('ix_alarms_customer', 'alarms', ['tenant_id', 'customer_id', 'created_at'], unique=False)
    op.create_index('ix_alarms_owner', 'alarms', ['tenant_id', 'owner_id', 'state'], unique=False)
    op.create_index('ix_alarms_queue', 'alarms', ['tenant_id', 'state', 'severity_rank', 'created_at'], unique=False)
    op.create_table('connector_runs',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('connector_id', sa.UUID(), nullable=False),
    sa.Column('job_id', sa.String(length=64), nullable=True),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('fetched', sa.Integer(), nullable=False),
    sa.Column('created', sa.Integer(), nullable=False),
    sa.Column('updated', sa.Integer(), nullable=False),
    sa.Column('unchanged', sa.Integer(), nullable=False),
    sa.Column('filtered', sa.Integer(), nullable=False),
    sa.Column('quarantined', sa.Integer(), nullable=False),
    sa.Column('cursor_before', sa.String(length=200), nullable=True),
    sa.Column('cursor_after', sa.String(length=200), nullable=True),
    sa.Column('http_calls', sa.Integer(), nullable=False),
    sa.Column('rate_limited', sa.Integer(), nullable=False),
    sa.Column('retries', sa.Integer(), nullable=False),
    sa.Column('ingestion_lag_ms', sa.BigInteger(), nullable=True),
    sa.Column('error_code', sa.String(length=40), nullable=True),
    sa.Column('error_message', sa.String(length=500), nullable=True),
    sa.CheckConstraint("kind IN ('fetch', 'sync', 'test')", name=op.f('ck_connector_runs_kind')),
    sa.CheckConstraint("status IN ('running', 'succeeded', 'partial', 'failed', 'skipped')", name=op.f('ck_connector_runs_status')),
    sa.ForeignKeyConstraint(['connector_id'], ['connectors.id'], name=op.f('fk_connector_runs_connector_id_connectors'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_connector_runs_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_connector_runs'))
    )
    op.create_index('ix_connector_runs_connector_started', 'connector_runs', ['connector_id', 'started_at'], unique=False)
    op.create_index(op.f('ix_connector_runs_tenant_id'), 'connector_runs', ['tenant_id'], unique=False)
    op.create_table('connector_state',
    sa.Column('connector_id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('cursor', sa.String(length=200), nullable=True),
    sa.Column('health', sa.String(length=16), nullable=False),
    sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_success_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('consecutive_failures', sa.Integer(), nullable=False),
    sa.Column('circuit_open_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_error_code', sa.String(length=40), nullable=True),
    sa.Column('last_error_message', sa.String(length=500), nullable=True),
    sa.Column('last_ingestion_lag_ms', sa.BigInteger(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("health IN ('unknown', 'healthy', 'degraded', 'failing', 'disabled')", name=op.f('ck_connector_state_health')),
    sa.ForeignKeyConstraint(['connector_id'], ['connectors.id'], name=op.f('fk_connector_state_connector_id_connectors'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_connector_state_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id', name=op.f('pk_connector_state'))
    )
    op.create_index(op.f('ix_connector_state_tenant_id'), 'connector_state', ['tenant_id'], unique=False)
    op.create_table('alarm_entities',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('alarm_id', sa.UUID(), nullable=False),
    sa.Column('type', sa.String(length=32), nullable=False),
    sa.Column('value', sa.String(length=1000), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_alarm_entities_alarm_id_alarms'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_alarm_entities_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_alarm_entities'))
    )
    op.create_index(op.f('ix_alarm_entities_alarm_id'), 'alarm_entities', ['alarm_id'], unique=False)
    op.create_index('ix_alarm_entities_lookup', 'alarm_entities', ['tenant_id', 'type', 'value'], unique=False)
    op.create_table('analyses',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('alarm_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('hypothesis', sa.Text(), nullable=True),
    sa.Column('evidence', sa.Text(), nullable=True),
    sa.Column('impact', sa.Text(), nullable=True),
    sa.Column('recommendations', sa.Text(), nullable=True),
    sa.Column('proposed_outcome', sa.String(length=32), nullable=True),
    sa.Column('author_id', sa.UUID(), nullable=True),
    sa.Column('author_label', sa.String(length=254), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("proposed_outcome IS NULL OR proposed_outcome IN ('true_positive_malicious', 'true_positive_authorized', 'benign', 'false_positive', 'duplicate')", name=op.f('ck_analyses_proposed_outcome')),
    sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_analyses_alarm_id_alarms'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_analyses_author_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_analyses_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_analyses')),
    sa.UniqueConstraint('alarm_id', 'version', name=op.f('uq_analyses_alarm_id_version'))
    )
    op.create_index(op.f('ix_analyses_alarm_id'), 'analyses', ['alarm_id'], unique=False)
    op.create_table('connector_errors',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=False),
    sa.Column('connector_id', sa.UUID(), nullable=False),
    sa.Column('ts', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('operation', sa.String(length=60), nullable=False),
    sa.Column('endpoint', sa.String(length=300), nullable=True),
    sa.Column('http_status', sa.Integer(), nullable=True),
    sa.Column('vendor_code', sa.String(length=100), nullable=True),
    sa.Column('error_code', sa.String(length=40), nullable=False),
    sa.Column('attempt', sa.Integer(), nullable=False),
    sa.Column('will_retry', sa.Boolean(), nullable=False),
    sa.Column('message', sa.String(length=500), nullable=True),
    sa.ForeignKeyConstraint(['connector_id'], ['connectors.id'], name=op.f('fk_connector_errors_connector_id_connectors'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['connector_runs.id'], name=op.f('fk_connector_errors_run_id_connector_runs'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_connector_errors_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_connector_errors'))
    )
    op.create_index(op.f('ix_connector_errors_connector_id'), 'connector_errors', ['connector_id'], unique=False)
    op.create_index(op.f('ix_connector_errors_run_id'), 'connector_errors', ['run_id'], unique=False)
    op.create_index(op.f('ix_connector_errors_tenant_id'), 'connector_errors', ['tenant_id'], unique=False)
    op.create_table('ingest_quarantine',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('connector_id', sa.UUID(), nullable=False),
    sa.Column('run_id', sa.UUID(), nullable=True),
    sa.Column('ts', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('external_id', sa.String(length=200), nullable=True),
    sa.Column('error', sa.Text(), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.ForeignKeyConstraint(['connector_id'], ['connectors.id'], name=op.f('fk_ingest_quarantine_connector_id_connectors'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['connector_runs.id'], name=op.f('fk_ingest_quarantine_run_id_connector_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_ingest_quarantine_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ingest_quarantine'))
    )
    op.create_index(op.f('ix_ingest_quarantine_connector_id'), 'ingest_quarantine', ['connector_id'], unique=False)
    op.create_index(op.f('ix_ingest_quarantine_tenant_id'), 'ingest_quarantine', ['tenant_id'], unique=False)
    op.create_table('journal_entries',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.Column('alarm_id', sa.UUID(), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=True),
    sa.Column('author_label', sa.String(length=254), nullable=False),
    sa.Column('type', sa.String(length=32), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('customer_visible', sa.Boolean(), nullable=False),
    sa.Column('sync_to_source', sa.Boolean(), nullable=False),
    sa.Column('refers_to', sa.UUID(), nullable=True),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("type IN ('note', 'action', 'customer_communication', 'state_change', 'assignment', 'enrichment', 'mentis', 'ingestion', 'sync')", name=op.f('ck_journal_entries_type')),
    sa.ForeignKeyConstraint(['alarm_id'], ['alarms.id'], name=op.f('fk_journal_entries_alarm_id_alarms'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_journal_entries_author_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['refers_to'], ['journal_entries.id'], name=op.f('fk_journal_entries_refers_to_journal_entries'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_journal_entries_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_journal_entries'))
    )
    op.create_index('ix_journal_alarm_created', 'journal_entries', ['alarm_id', 'created_at'], unique=False)


    grant_app_role(["connectors", "connector_state", "connector_runs", "connector_errors", "ingest_quarantine",
                    "alarms", "alarm_entities", "idempotency_keys"])
    # The journal and analysis versions are append-only for the application.
    grant_app_role(["journal_entries", "analyses"], privileges="SELECT, INSERT")
    for table in ("connectors", "connector_state", "connector_runs", "connector_errors", "ingest_quarantine",
                  "alarms", "alarm_entities", "journal_entries", "analyses"):
        enable_tenant_rls(table)
    # Idempotency keys of platform users have no tenant: the shared policy covers them (platform scope only).
    enable_tenant_rls("idempotency_keys")

def downgrade() -> None:
    op.drop_index('ix_journal_alarm_created', table_name='journal_entries')
    op.drop_table('journal_entries')
    op.drop_index(op.f('ix_ingest_quarantine_tenant_id'), table_name='ingest_quarantine')
    op.drop_index(op.f('ix_ingest_quarantine_connector_id'), table_name='ingest_quarantine')
    op.drop_table('ingest_quarantine')
    op.drop_index(op.f('ix_connector_errors_tenant_id'), table_name='connector_errors')
    op.drop_index(op.f('ix_connector_errors_run_id'), table_name='connector_errors')
    op.drop_index(op.f('ix_connector_errors_connector_id'), table_name='connector_errors')
    op.drop_table('connector_errors')
    op.drop_index(op.f('ix_analyses_alarm_id'), table_name='analyses')
    op.drop_table('analyses')
    op.drop_index('ix_alarm_entities_lookup', table_name='alarm_entities')
    op.drop_index(op.f('ix_alarm_entities_alarm_id'), table_name='alarm_entities')
    op.drop_table('alarm_entities')
    op.drop_index(op.f('ix_connector_state_tenant_id'), table_name='connector_state')
    op.drop_table('connector_state')
    op.drop_index(op.f('ix_connector_runs_tenant_id'), table_name='connector_runs')
    op.drop_index('ix_connector_runs_connector_started', table_name='connector_runs')
    op.drop_table('connector_runs')
    op.drop_index('ix_alarms_queue', table_name='alarms')
    op.drop_index('ix_alarms_owner', table_name='alarms')
    op.drop_index('ix_alarms_customer', table_name='alarms')
    op.drop_index('ix_alarms_closed_at', table_name='alarms')
    op.drop_table('alarms')
    op.drop_index(op.f('ix_idempotency_keys_created_at'), table_name='idempotency_keys')
    op.drop_table('idempotency_keys')
    op.drop_index('uq_connectors_tenant_name', table_name='connectors')
    op.drop_index(op.f('ix_connectors_tenant_id'), table_name='connectors')
    op.drop_index(op.f('ix_connectors_customer_id'), table_name='connectors')
    op.drop_table('connectors')
