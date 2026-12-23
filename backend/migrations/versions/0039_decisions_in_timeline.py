"""The decisions on investigations (requests, approvals, rejections, stops, held queries) already made are written to the
alarms' timelines, from the audit log and the investigation steps, with their author and time (app/services/history.py).

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-23 19:40:00
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0039'
down_revision: str | None = '0038'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INTO = """INSERT INTO journal_entries (id, tenant_id, alarm_id, author_id, author_label, type, body,
                                       organization_visible, sync_to_source, details, created_at) """


def upgrade() -> None:
    op.execute(INTO + """
        SELECT gen_random_uuid(), a.tenant_id, a.id, u.id,
               CASE WHEN l.actor_type = 'system' AND l.action = 'ai.analysis.requested' THEN 'Nexum'
                    ELSE coalesce(u.display_name, l.actor_label, 'Nexum') END,
               'mentis',
               CASE l.action WHEN 'investigation.verdict.rejected' THEN coalesce(l.changes->>'reason', '')
                             WHEN 'investigation.verdict.approved' THEN coalesce(l.changes->>'comment', '')
                             WHEN 'ai.analysis.requested' THEN CASE WHEN rej.found THEN '' ELSE coalesce(r.question, '') END
                             ELSE '' END,
               false, false,
               jsonb_strip_nulls(jsonb_build_object(
                   'migrated_from', 'audit',
                   'event', CASE l.action WHEN 'investigation.verdict.rejected' THEN 'verdict_rejected'
                                          WHEN 'investigation.verdict.approved' THEN 'verdict_approved'
                                          WHEN 'investigation.stopped' THEN 'investigation_stopped'
                                          ELSE 'investigation_requested' END,
                   'run_id', l.changes->'run_id', 'outcome', l.changes->'outcome', 'edited', l.changes->'edited',
                   'automatic', l.changes->'automatic', 'sent_to_source', l.changes->'sent_to_source',
                   'after_rejection', CASE WHEN rej.found THEN true END)),
               l.ts
        FROM audit_log l
        JOIN alarms a ON a.id::text = l.target_id AND a.tenant_id = l.tenant_id
        LEFT JOIN users u ON u.id = l.actor_id
        LEFT JOIN ai_runs r ON r.id::text = l.changes->>'run_id'
        LEFT JOIN LATERAL (SELECT true AS found FROM ai_runs p
                           WHERE p.alarm_id = a.id AND p.id <> r.id AND p.review_state = 'rejected'
                             AND p.review_reason = r.question LIMIT 1) rej ON true
        WHERE l.target_type = 'alarm' AND l.outcome = 'succeeded'
          AND l.action IN ('investigation.verdict.rejected', 'investigation.verdict.approved', 'investigation.stopped',
                           'ai.analysis.requested')
        ORDER BY l.id
    """)
    for event, who, at in (("query_dismissed", "dismissed_by", "dismissed_at"),
                           ("query_approved", "approved_by", "approved_at")):
        op.execute(INTO + f"""
            SELECT gen_random_uuid(), s.tenant_id, s.alarm_id, NULL, left(s.data->>'{who}', 254), 'mentis',
                   coalesce(s.data->>'purpose', ''), false, false,
                   jsonb_build_object('migrated_from', 'audit', 'event', '{event}', 'run_id', s.run_id::text, 'step', s.seq),
                   (s.data->>'{at}')::timestamptz
            FROM investigation_steps s
            WHERE s.kind = 'query' AND s.data->>'{who}' IS NOT NULL AND s.data->>'{at}' IS NOT NULL
        """)


def downgrade() -> None:
    op.execute("DELETE FROM journal_entries WHERE details->>'migrated_from' = 'audit'")
