-- A large installation to measure: alarms, entities, investigations and cases made in the first tenant with sources, by
-- copying its own. Only for a database made for the test (loadtest/README.md):
--   psql -d nexum_load -v alarms=100000 -f loadtest/data.sql
\set ON_ERROR_STOP on
\timing on
SET synchronous_commit = off;

SELECT tenant_id AS tenant FROM connectors GROUP BY tenant_id ORDER BY count(*) DESC, tenant_id LIMIT 1 \gset

CREATE TEMP TABLE sources AS
SELECT row_number() OVER (ORDER BY id) - 1 AS n, id, organization_id, type FROM connectors WHERE tenant_id = :'tenant';

-- Twenty analysts (load-1@load.test ...) with the password of the tenant's first analyst, on every organization.
INSERT INTO users (id, tenant_id, email, display_name, password_hash, role, status, all_organizations, mfa_required,
                   totp_enabled, failed_logins, version)
SELECT gen_random_uuid(), :'tenant', 'load-' || i || '@load.test', 'Analyst ' || i, u.password_hash, 'analyst', 'active', true,
       false, false, 0, 1
FROM generate_series(1, 20) i, LATERAL (SELECT password_hash FROM users WHERE tenant_id = :'tenant'
                                        AND role IN ('analyst', 'soc_lead') ORDER BY created_at LIMIT 1) u;
INSERT INTO user_organizations (user_id, organization_id, tenant_id)
SELECT u.id, o.id, :'tenant' FROM users u, organizations o WHERE u.email LIKE '%@load.test' AND o.tenant_id = :'tenant';

-- The last 2% are open, the others closed; one in seven repeats another. Sixty days of history.
CREATE TEMP TABLE made AS
SELECT i, gen_random_uuid() AS id, s.id AS connector_id, s.organization_id, s.type,
       now() - (:alarms - i) * (interval '60 days' / :alarms) AS at, i > :alarms * 0.98 AS open,
       i % 7 = 0 AS repeats, (ARRAY['low', 'low', 'medium', 'medium', 'medium', 'high', 'high', 'critical'])[1 + i % 8] AS severity,
       (i / 4) % 6000 AS account, (i / 3) % 9000 AS host, i / 5 AS story
FROM generate_series(1, :alarms) i JOIN sources s ON s.n = (i / 5) % (SELECT count(*) FROM sources);
CREATE INDEX ON made (i);

SELECT setval(pg_get_serial_sequence('cases', 'number'), (SELECT coalesce(max(number), 0) + 1 FROM cases)) \g /dev/null
INSERT INTO cases (id, tenant_id, organization_id, title, subjects, reason, severity, alarm_count, status, state, outcome,
                   closed_at, first_event_at, last_event_at, created_at, updated_at, version)
SELECT gen_random_uuid(), :'tenant', min(organization_id::text)::uuid, 'load ' || story, jsonb_build_array('host-' || min(host)),
       'grouping', 'high', count(*) FILTER (WHERE NOT repeats), CASE WHEN bool_and(open) THEN 'to_verify' ELSE 'confirmed' END,
       CASE WHEN bool_and(open) THEN 'new' ELSE 'closed' END, CASE WHEN bool_and(open) THEN NULL ELSE 'benign' END,
       CASE WHEN bool_and(open) THEN NULL ELSE max(at) + interval '2 hours' END, min(at), max(at), min(at), max(at), 1
FROM made WHERE story % 2 = 0 GROUP BY story HAVING count(*) FILTER (WHERE NOT repeats) > 1;

INSERT INTO alarms (id, tenant_id, organization_id, connector_id, source_type, external_id, external_ref, title, description,
                    severity, state, outcome, closed_at, rule_name, mitre_tactics, case_id, case_status, grouping_checked_at,
                    first_event_at, last_event_at, source_created_at, source_updated_at, content_hash, raw, version, created_at, updated_at,
                    mitre_techniques, products)
SELECT m.id, :'tenant', m.organization_id, m.connector_id, m.type, 'load-' || m.i, '#' || (100000 + m.i),
       (ARRAY['Sign-in from anonymous IP address', 'Encoded PowerShell command executed', 'Internal port scan',
              'Mailbox forwarding rule to external domain', 'DNS beaconing to low-reputation domain'])[1 + m.i % 5] || ' ' || m.host,
       repeat(md5(m.i::text) || ' ', 12), m.severity, CASE WHEN m.open THEN 'new' ELSE 'closed' END,
       CASE WHEN m.open THEN NULL ELSE 'benign' END, CASE WHEN m.open THEN NULL ELSE m.at + interval '2 hours' END,
       'Rule ' || m.i % 40, ARRAY['InitialAccess'], c.id, CASE WHEN c.id IS NOT NULL THEN 'confirmed' END, m.at, m.at, m.at, m.at, m.at,
       md5(m.i::text), jsonb_build_object('event', (SELECT jsonb_agg(md5(m.i::text || k)) FROM generate_series(1, 150) k)),
       1, m.at, m.at, '{}', ARRAY['Load test']
FROM made m LEFT JOIN cases c ON c.title = 'load ' || m.story AND c.tenant_id = :'tenant';
UPDATE alarms a SET duplicate_of = b.id, state = CASE WHEN m.open THEN 'in_series' ELSE a.state END,
                    outcome = CASE WHEN m.open THEN NULL ELSE 'duplicate' END
FROM made m JOIN made b ON b.i = m.i - 1 WHERE a.id = m.id AND m.repeats AND m.i > 1 AND b.open = m.open;
UPDATE cases c SET main_alarm_id = (SELECT id FROM alarms a WHERE a.case_id = c.id AND a.duplicate_of IS NULL ORDER BY created_at LIMIT 1)
WHERE title LIKE 'load %';

INSERT INTO alarm_entities (tenant_id, alarm_id, type, value)
SELECT :'tenant'::uuid, id, 'account', 'user' || account || '@load.test' FROM made
UNION ALL SELECT :'tenant'::uuid, id, 'host', 'host-' || host || '.load.test' FROM made
UNION ALL SELECT :'tenant'::uuid, id, 'ip', '10.' || host % 200 || '.' || account % 250 || '.' || i % 250 FROM made;

-- An investigation for two alarms in three, with its steps for those of the last days.
CREATE TEMP TABLE run AS
SELECT gen_random_uuid() AS run_id, m.id AS alarm_id, m.organization_id, m.i, m.at, m.open
FROM made m WHERE NOT m.repeats AND m.i % 3 > 0;
INSERT INTO ai_runs (id, investigation_id, tenant_id, organization_id, alarm_id, mode, trigger, status, kind, model, result,
                     input_tokens, output_tokens, requested_label, created_at, started_at, finished_at, review_state, version, of_case)
SELECT run_id, run_id, :'tenant', organization_id, alarm_id, 'llm', 'automatic', 'succeeded', 'investigation', 'load',
       jsonb_build_object('verdict', jsonb_build_object('outcome', 'benign', 'confidence', 0.8, 'summary', repeat(md5(i::text) || ' ', 20),
         'questions', '[]'::jsonb, 'evidence', '[]'::jsonb)),
       9000, 900, 'Nexum', at, at, at + interval '3 minutes', CASE WHEN open THEN 'awaiting' ELSE 'approved' END, 1, false
FROM run;
INSERT INTO investigation_steps (id, tenant_id, run_id, alarm_id, seq, kind, status, data, version, created_at)
SELECT gen_random_uuid(), :'tenant', r.run_id, r.alarm_id, k, 'query', 'ok',
       jsonb_build_object('purpose', 'Load', 'query', 'SigninLogs', 'rows', 50, 'sample',
         (SELECT jsonb_agg(jsonb_build_object('TimeGenerated', r.at, 'Account', md5(r.i::text || j), 'IP', md5(j::text))) FROM generate_series(1, 50) j)),
       1, r.at
FROM run r, generate_series(1, 20) k WHERE r.i > :alarms * 0.96;
ANALYZE;
SELECT count(*) AS alarms, count(*) FILTER (WHERE state <> 'closed') AS open FROM alarms WHERE tenant_id = :'tenant';
SELECT count(*) AS cases FROM cases; SELECT count(*) AS runs FROM ai_runs; SELECT count(*) AS steps FROM investigation_steps;
SELECT pg_size_pretty(pg_database_size(current_database())) AS size;
