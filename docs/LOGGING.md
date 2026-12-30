# Nexum – Logging and observability

_Last updated: 2026-12-05. Part of the design; `docs/DESIGN.md` links here._

Nexum keeps four separate records, each with one purpose. They never replace each other.

| Record | Question it answers | Where | Who reads it |
| --- | --- | --- | --- |
| **Application log** | What did the software do, and why did it fail? | JSON lines on stdout, per container | Super Admin, operators |
| **Audit log** | Who did what, when, from where, with what result? | PostgreSQL `audit_log` (append-only, hash-chained) | Tenant Admin (own tenant), Super Admin (all) |
| **Integration log** | What happened in every exchange with a SIEM, an EDR or Mentis? | PostgreSQL `connector_runs`, `connector_errors` | Tenant Admin, SOC Lead, Super Admin |
| **Platform events** | Is the platform healthy right now, and what changed? | PostgreSQL `platform_events` | Service status page, notifications |

Metrics (Prometheus) and health endpoints complete the picture (see *Metrics and health*).

## Correlation

Every log line, audit record, run and event carries the identifiers needed to follow one action end to end.

| Field | Created by | Propagated to |
| --- | --- | --- |
| `request_id` | `web` (nginx) or `api` if missing; returned as `X-Request-ID` | Every log line of the request, audit records, jobs it enqueues, outbound calls (as a header where the vendor accepts one) |
| `job_id` | Producer when enqueuing to a Redis Stream | Worker log lines, `connector_runs.job_id` |
| `run_id` | Worker at the start of a connector run | Every line and error of that run |
| `session_id` (hashed) | Authentication | Audit records, application log |
| `tenant_id`, `organization_id`, `user_id`, `connector_id`, `alarm_id`, `incident_id` | Request / job context | Every record where they apply |

- The UI shows the `request_id` in every error message ("Error code: 7f3a9c21"), so a user's report leads straight to the log lines.
- Context is bound once (structlog `contextvars`) at the edge of a request or job; code never passes identifiers by hand to the logger.

## Application log

### Format

One JSON object per line, UTF-8, on stdout. Docker rotates the files (`max-size`, `max-file`); forwarding is optional (see *Forwarding*). Command-line tools (`python -m app.cli`) write the same lines to stderr, keeping their own output on stdout.

```json
{
  "ts": "2026-12-05T21:23:00.412Z",
  "level": "info",
  "service": "worker",
  "version": "0.2.0",
  "event": "connector.run.completed",
  "msg": "Connector run completed",
  "request_id": null,
  "job_id": "1733433780412-0",
  "run_id": "r_01JEX6…",
  "tenant_id": "t_01JE…",
  "organization_id": "c_01JE…",
  "connector_id": "k_01JE…",
  "duration_ms": 1840,
  "fetched": 14,
  "created": 3,
  "updated": 11
}
```

### Required fields

`ts` (UTC, ISO 8601, milliseconds), `level`, `service` (`api`, `worker`, `scheduler`, `web`), `version`, `event`, `msg`. Context fields are present when known; absent fields are omitted, never `""`.

Errors add `error.type`, `error.message` and, at `error` level only, `error.stack`.

### Levels

| Level | Use | Example |
| --- | --- | --- |
| `debug` | Diagnostic detail; off in production unless enabled per service | Parsed page 3 of 7 |
| `info` | Normal, meaningful state change | Connector run completed, user signed in |
| `warning` | Something failed and was handled; no data lost | SIEM answered 429, retried after 30 s |
| `error` | An operation failed; a person may need to act | Connector run failed after all retries |
| `critical` | The service cannot do its job | Database unreachable at startup |

No `print`, no unstructured logging. A handled exception is logged once, where it is handled.

### Event names

- Form: `<domain>.<object>.<action>[.<outcome>]`, lower case, dots. Examples: `auth.login.succeeded`, `alarm.ownership.conflict`, `connector.fetch.rate_limited`.
- **Single catalogue:** every event name is a constant in `backend/app/core/events.py`, with level, description and fields. A test fails if code emits a name that is not in the catalogue, or the catalogue has a name that this document does not list (see *Event reference*).

### Redaction

- **Allow-list serialisation:** only declared fields are logged. Request and response bodies are never logged whole.
- Never logged: passwords, TOTP codes and secrets, session tokens, cookies, `Authorization` headers, API keys, client secrets, invitation and reset tokens.
- Raw alarm payloads and entities (user names, host names, IPs of organizations) are stored in the database, not in the application log. Log lines refer to them by `alarm_id`.
- A redaction filter on the logger replaces any value matching secret patterns (bearer tokens, JWTs, private keys) with `[REDACTED]`, as a second barrier.

### Frontend errors

- React error boundaries and failed requests send a report to `POST /api/v1/client-errors` (rate-limited per session): route, build version, `request_id` of the failing call, error type and message, browser. Logged as `ui.error.reported`.

## Audit log

### What is recorded

Every authentication event, every change to tenants, organizations, users, roles, scopes, connectors, Mentis settings, SLA policies and tenant settings, and every action on alarms and incidents (ownership, state, outcome, journal entry, analysis save, merge, reopen, Mentis request). Permission denials are recorded too.

### Record

| Field | Content |
| --- | --- |
| `id`, `ts` | Sequence and UTC time |
| `tenant_id` | Null for platform actions |
| `actor_type`, `actor_id` | `user`, `service_account` or `system` |
| `actor_ip`, `user_agent`, `session_id` (hashed) | Origin |
| `action` | Event name from the catalogue (`alarm.state.changed`, `user.role.changed`, …) |
| `target_type`, `target_id` | What was acted on |
| `outcome` | `succeeded`, `denied`, `failed` |
| `changes` | Before/after of changed fields, secrets replaced by `[SET]` / `[CHANGED]` |
| `request_id` | Correlation |
| `prev_hash`, `hash` | SHA-256 chain per tenant |

- **Append-only:** the application database role has `INSERT` and `SELECT` only on `audit_log`; no `UPDATE`, no `DELETE`.
- **Tamper evidence:** each record's `hash` covers its content and the previous record's hash. `python -m app.cli audit verify` checks the chain; the result is a platform event.
- Written in the same database transaction as the change it records: a change without its audit record cannot exist.
- UI: *Audit log* page with filters (time, actor, action, target, outcome) and CSV export; Tenant Admins see their tenant, Super Admin everything.

## Integration log

Every connector run (fetch or outbound sync) and every Mentis call is recorded.

### `connector_runs`

| Field | Content |
| --- | --- |
| `run_id`, `job_id`, `connector_id`, `kind` | `fetch`, `sync`, `test` |
| `started_at`, `finished_at`, `duration_ms` | Timing |
| `status` | `succeeded`, `partial`, `failed`, `skipped` (circuit open) |
| `fetched`, `created`, `updated`, `unchanged`, `quarantined` | Counts |
| `cursor_before`, `cursor_after` | Checkpoint |
| `http_calls`, `rate_limited`, `retries` | Exchange counters |
| `ingestion_lag_ms` | Newest alarm: source creation → stored in Nexum |
| `error_code`, `error_message` | Last error, normalised |

### `connector_errors`

One row per failed exchange: `run_id`, time, operation, endpoint path (no query string with secrets), HTTP status, vendor error code, normalised `error_code` (`auth_failed`, `permission_denied`, `not_found`, `rate_limited`, `timeout`, `server_error`, `conflict`, `invalid_response`, `network`), attempt number, will-retry flag.

- UI: connector panel → *Runs* tab (timeline, filters by status) and *Errors* tab; each run opens its errors and quarantined records.
- Mentis calls use the same tables with `kind = mentis_chat | mentis_triage` and the Mentis integration as the connector.

## Platform events

Operational facts that matter to people: a connector became degraded or failed, recovered, a circuit opened or closed, a dead-letter job appeared, a sync backlog crossed its threshold, the audit chain check failed, a worker stopped, a migration ran, a release was installed.

| Field | Content |
| --- | --- |
| `id`, `ts`, `tenant_id` (null = platform) | |
| `component` | `connector:<id>`, `worker`, `scheduler`, `database`, `redis`, `mentis`, `audit` |
| `severity` | `info`, `warning`, `error`, `critical` |
| `event`, `message` | Catalogue name, human text (translated in the UI by `event`) |
| `opened_at`, `resolved_at` | A problem stays open until resolved; Service status shows open ones |

Platform events drive the Service status page and notifications (email / Microsoft Teams / webhook, tenant setting).

## Metrics and health

### Health endpoints (internal network only)

| Endpoint | Meaning |
| --- | --- |
| `GET /health/live` | Process is running |
| `GET /health/ready` | Database and Redis reachable, migrations at head; used by Docker healthchecks and the reverse proxy |

### Prometheus metrics (`/metrics`, internal, not published)

| Metric | Type | Labels |
| --- | --- | --- |
| `nexum_http_requests_total` | counter | `route`, `method`, `status` |
| `nexum_http_request_duration_seconds` | histogram | `route`, `method` |
| `nexum_ws_connections` | gauge | |
| `nexum_ws_events_sent_total` | counter | `type` |
| `nexum_connector_runs_total` | counter | `connector_type`, `kind`, `status` |
| `nexum_connector_run_duration_seconds` | histogram | `connector_type`, `kind` |
| `nexum_ingestion_lag_seconds` | histogram | `connector_type` |
| `nexum_connector_state` | gauge (0–3) | `connector_id`, `state` |
| `nexum_stream_pending` | gauge | `stream` |
| `nexum_outbox_pending` | gauge | |
| `nexum_dead_letter_total` | gauge | `stream` |
| `nexum_alarms_open` | gauge | `tenant_id`, `severity` |
| `nexum_db_pool_in_use` | gauge | `service` |

Labels never contain user-controlled free text. A Grafana dashboard definition ships in `deploy/grafana/` (optional stack).

## Forwarding

- **Audit log → organization or SOC SIEM:** per tenant, syslog RFC 5424 over TLS or CEF; delivery through the outbox with retries, so a SIEM outage delays but never loses records.
- **Application log:** any Docker logging driver, or a log shipper reading the JSON lines; nothing in Nexum depends on it.

## Retention

| Record | Kept |
| --- | --- |
| Application log, client error reports | Docker rotation (20 MB × 5 per container) |
| Audit log | Whole: it is a chain, a deleted record would break its verification |
| `connector_runs` (ended), `connector_errors` | 30 days |
| `ingest_quarantine` | 30 days from the last time the source gave the record |
| Platform events | 90 days, once resolved; an open problem stays |
| Guardrail interventions | 180 days |

Purges run in the scheduler every hour, in batches (`backend/app/services/retention.py`), and are themselves logged (`retention.purge.completed`). The times are not settings.

## Event reference

The catalogue lives in `backend/app/core/events.py`; `backend/tests/test_event_catalogue.py` keeps this table and the code identical, and checks that code logs only catalogue names.

| Event | Level | Audit | Meaning |
| --- | --- | --- | --- |
| `auth.login.succeeded` | info | yes | Password and second factor accepted, session created |
| `auth.login.failed` | warning | yes | Wrong password or code |
| `auth.login.locked` | warning | yes | Account locked after repeated failures |
| `auth.mfa.enrolled` | info | yes | TOTP activated |
| `auth.mfa.reset` | info | yes | Admin reset a user's second factor |
| `auth.session.revoked` | info | yes | Session ended by user, admin or password change |
| `auth.password.changed` | info | yes | Password changed |
| `auth.password.reset_requested` | info | yes | Password reset link created |
| `auth.invitation.accepted` | info | yes | Invitation accepted and password set |
| `access.denied` | warning | yes | Permission check failed |
| `tenant.created` | info | yes | Tenant created |
| `tenant.updated` | info | yes | Tenant updated |
| `tenant.suspended` | info | yes | Tenant suspended |
| `organization.created` | info | yes | Organization created |
| `organization.updated` | info | yes | Organization updated |
| `data.purged` | warning | yes | All the alarms, or the cases, of a tenant or of some organizations deleted by an admin |
| `organization.deleted` | info | yes | Organization deleted |
| `user.invited` | info | yes | User invited |
| `user.updated` | info | yes | User updated |
| `user.disabled` | info | yes | User disabled |
| `user.deleted` | info | yes | User deleted |
| `user.role.changed` | info | yes | User role changed |
| `user.scope.changed` | info | yes | User organization scope changed |
| `settings.changed` | info | yes | Tenant or platform setting changed |
| `connector.created` | info | yes | Connector created |
| `connector.updated` | info | yes | Connector updated |
| `connector.deleted` | info | yes | Connector deleted |
| `connector.enabled` | info | yes | Connector enabled |
| `connector.disabled` | info | yes | Connector disabled |
| `connector.test.succeeded` | info | yes | Connector test succeeded |
| `connector.test.failed` | warning | yes | Connector test failed |
| `connector.run.started` | debug | no | Connector run started |
| `connector.run.completed` | info | no | Connector run completed |
| `connector.run.failed` | error | no | Connector run failed |
| `connector.fetch.rate_limited` | warning | no | Source answered with a rate limit |
| `connector.fetch.retry` | warning | no | Source call retried |
| `connector.record.quarantined` | warning | no | Malformed source record kept for inspection |
| `connector.circuit.opened` | warning | no | Circuit breaker opened |
| `connector.circuit.closed` | info | no | Circuit breaker closed |
| `connector.state.changed` | warning | no | Connector health state got worse (degraded or failing) |
| `connector.state.recovered` | info | no | Connector health state is back to healthy |
| `simulator.cleared` | warning | yes | Simulated alarms and cases deleted, configuration kept, sources read again |
| `simulator.evaluation.removed` | info | yes | Organizations of the evaluations deleted with their data |
| `simulator.evaluation.started` | info | no | Evaluation of the investigations started on alarms whose truth is known |
| `simulator.loaded` | info | yes | Simulated tenant created from a scenario and the scenario started |
| `simulator.reset` | warning | yes | Simulated tenants and all their data deleted, scenario stopped |
| `connector.reconciliation.mismatch` | warning | no | Source and Nexum counts differ |
| `sync.job.failed` | warning | no | Outbound sync attempt failed, will retry |
| `sync.job.dead_lettered` | error | no | Outbound sync gave up after max attempts |
| `sync.job.retried` | info | yes | Dead-letter job retried by a user |
| `alarm.created` | info | no | New alarm stored |
| `alarm.updated_from_source` | info | no | Alarm updated from its source |
| `alarm.linked` | info | yes | Same detection from another source linked |
| `alarm.ownership.taken` | info | yes | Analyst took ownership |
| `alarm.ownership.released` | info | yes | Ownership released |
| `alarm.ownership.assigned` | info | yes | Alarm assigned to a user |
| `alarm.ownership.conflict` | info | no | Another analyst took the alarm first |
| `alarm.version.conflict` | info | no | Stale write rejected |
| `alarm.state.changed` | info | yes | Alarm state changed |
| `alarm.closed` | info | yes | Alarm closed with an outcome |
| `alarm.ownership.released_stalled` | info | yes | Stalled alarm released back to the queue |
| `alarm.reopened` | info | yes | Alarm reopened |
| `alarm.sla.breached` | warning | yes | SLA breached |
| `journal.entry.added` | info | yes | Journal entry added |
| `incident.created` | info | yes | Incident created |
| `incident.updated` | info | yes | Incident updated |
| `incident.closed` | info | yes | Incident closed |
| `incident.alarm_added` | info | yes | Alarm added to an incident |
| `ai.analysis.requested` | info | yes | AI analysis of an alarm requested |
| `ai.analysis.completed` | info | no | AI analysis finished with a proposal |
| `ai.analysis.postponed` | info | no | An automatic investigation waits for room within the usage limits |
| `ai.analysis.failed` | warning | no | AI analysis ended without a proposal |
| `ai.run.interrupted` | warning | no | AI run lost by its worker (stopped or restarted mid-run) |
| `ai.run.failed` | error | no | An AI run ended on an unexpected internal error (stack logged) |
| `ai.language.failed` | error | no | The language of a request could not be identified (the analyst's own is used) |
| `ai.run.result_discarded` | warning | no | A run's result arrived after the run was ended as interrupted |
| `ai.verdict.checked` | info | no | A proposed verdict was checked (rules and checker model): mode, status, issues |
| `ai.verdict.correction_failed` | warning | no | The model failed while correcting a checked verdict: the verdict stands |
| `ai.verdict.check_unavailable` | warning | no | The checker model could not check a verdict (the rules still did) |
| `ai.mentis.failed` | warning | no | Mentis gave no answer to an investigation's question (code, reason, duration) |
| `ai.model.adapted` | info | no | A model refuses a request setting: left out, or changed, from now on |
| `ai.model.retried` | warning | no | A model turn failed (server or connection error, rate limit) and is asked again |
| `ai.reply.truncated` | warning | no | A model's reply was cut at its length limit (what filled it: reasoning, answer) |
| `ai.context.shortened` | warning | no | Oldest tool results shortened to fit the model's context window |
| `ai.context.exceeded` | warning | no | AI run stopped: the conversation exceeds the model's context window |
| `ai.context.cut_by_server` | warning | no | Run stopped: the model's server cuts the conversation (smaller context) |
| `ai.context.truncated` | warning | no | The model read its whole context window: its server likely cut the conversation |
| `ai.settings.updated` | info | yes | AI analysis settings changed (platform, tenant or organization) |
| `guardrail.changed` | info | yes | A guardrail was changed or restored (platform, tenant or organization) |
| `guardrail.rule.created` | info | yes | A rule was added to an organization's guardrails |
| `guardrail.rule.updated` | info | yes | A rule of an organization was changed, turned on or off |
| `guardrail.rule.deleted` | info | yes | A rule of an organization was deleted |
| `guardrail.intervened` | info | no | A guardrail stopped or flagged something on an alarm |
| `ai.prompt.saved` | info | yes | A new version of a prompt was saved and is in use (platform or tenant) |
| `ai.prompt.activated` | info | yes | An earlier version of a prompt, or the inherited text, was put back in use |
| `ai.provider.created` | info | yes | Language model provider added |
| `ai.provider.updated` | info | yes | Language model provider changed |
| `ai.provider.deleted` | info | yes | Language model provider removed |
| `source.query.run` | info | yes | A read-only query ran on an alarm's source |
| `source.query.held` | info | no | A query outside the organization's limits waits for an analyst's approval |
| `source.query.refused` | warning | no | A query was refused: the source cannot run it or it is not a plain read |
| `source.query.failed` | warning | no | A query on the source failed |
| `investigation.verdict.approved` | info | yes | An analyst approved the proposed verdict and source update |
| `investigation.verdict.rejected` | info | yes | An analyst rejected the proposed verdict, with a reason |
| `investigation.query.dismissed` | info | yes | An analyst dismissed a query held for approval |
| `investigation.stopped` | info | yes | An analyst stopped an investigation in progress |
| `integration.created` | info | yes | An integration of an organization was added |
| `integration.updated` | info | yes | An integration of an organization was changed |
| `integration.deleted` | info | yes | An integration of an organization was deleted |
| `integration.tested` | info | yes | An integration's connection was tested |
| `integration.called` | info | no | A read operation ran on an organization's integration |
| `integration.failing` | error | no | An integration refuses its credentials |
| `alarm.duplicate.detected` | info | yes | A new alarm repeats an open one (same detection, same entity, 24 hours) |
| `alarm.duplicate.failed` | error | no | Detecting duplicates among new alarms failed; the alarms were imported |
| `alarm.duplicate.closed` | info | yes | Duplicates were closed when the verdict of the alarm they repeat was approved |
| `alarm.duplicate.separated` | info | yes | An analyst separated an occurrence from its series: it is an alarm of its own |
| `case.created` | info | yes | A new case to verify: grouped at arrival, linked by an investigation, or created by an analyst |
| `case.alarm.added` | info | yes | An alarm joined a case (investigation or analyst) |
| `case.alarm.removed` | info | yes | An alarm left its case (taken out by an analyst or by the approved verdict) |
| `case.merged` | info | yes | An analyst merged two cases |
| `case.dissolved` | info | yes | A case not decided yet, left with one alarm, was dissolved |
| `case.analyses.started` | info | no | The investigation of a case started those of its other alarms and waits for them |
| `case.analyses.failed` | error | no | The investigations of a case's alarms failed to start; the case's goes on |
| `case.chain.failed` | error | no | Turning an investigation's chain into a case failed; the verdict was stored |
| `case.verdict.propagated` | info | yes | An approved verdict's source update was queued for the other alarms of the case |
| `case.grouped` | info | no | Alarms that share an entity were grouped at arrival into a new case to verify |
| `case.merge.proposed` | info | yes | An alarm matched two cases: merging them was proposed to the analyst |
| `case.merge.dismissed` | info | yes | An analyst dismissed a proposal to merge two cases |
| `case.alarms.aligned` | info | yes | The owner or the state of a case went to its open alarms |
| `case.confirmed` | info | yes | The approval of its verdict confirmed the case and its alarms |
| `case.grouping.failed` | error | no | Grouping a new alarm at arrival failed; the alarm stays alone |
| `ai.auto_approval.failed` | error | no | Approving a verdict by the approval policy failed; it waits for an analyst |
| `tuning.proposal.created` | info | yes | Nexum proposed a tuning of a detection rule after repeated false positives |
| `tuning.proposal.accepted` | info | yes | An analyst accepted a detection tuning proposal |
| `tuning.proposal.dismissed` | info | yes | An analyst dismissed a detection tuning proposal |
| `tuning.run.failed` | error | no | The search for detection tuning proposals failed |
| `integration.action` | info | no | An approved action ran on an organization's integration (SOAR playbook) |
| `playbook.run.requested` | info | yes | An analyst approved starting a SOAR playbook on an alarm |
| `playbook.run.started` | info | yes | A SOAR playbook was started on an alarm |
| `playbook.run.failed` | error | yes | A SOAR playbook did not start, or its start has no known outcome (dead letter) |
| `playbook.run.resent` | info | yes | An analyst asked again to start a playbook that failed |
| `platform.integrations.changed` | warning | yes | The Super Admin changed the enabled integration types |
| `source.schema.refreshed` | info | no | The schema of a source was read |
| `source.schema.failed` | warning | no | The schema of a source could not be read |
| `source.update.queued` | info | no | An approved update of a source incident was queued |
| `source.update.sent` | info | yes | An update was written to the source incident |
| `source.update.retry` | warning | no | Writing an update to the source failed; it will be retried |
| `source.update.failed` | error | yes | An update could not be written to the source (dead letter) |
| `source.update.resent` | info | yes | An analyst sent a failed update again |
| `ws.connected` | debug | no | WebSocket connected |
| `ws.disconnected` | debug | no | WebSocket disconnected |
| `ws.resync` | info | no | Client caught up after reconnect |
| `ui.error.reported` | warning | no | Frontend error report |
| `http.request.completed` | info | no | HTTP request served |
| `http.request.failed` | error | no | Unhandled error while serving a request |
| `audit.chain.verified` | info | no | Audit chain verified |
| `audit.chain.broken` | critical | no | Audit chain verification failed |
| `retention.purge.completed` | info | no | Retention purge completed |
| `scheduler.job.completed` | debug | no | Scheduled job completed |
| `scheduler.job.failed` | error | no | Scheduled job failed |
| `scheduler.leadership.acquired` | info | no | This scheduler became the active one |
| `system.startup` | info | no | Service started |
| `system.shutdown` | info | no | Service stopped |
| `system.migration.applied` | info | no | Database migrations applied |
| `system.dependency.unavailable` | critical | no | Database or Redis unreachable |
| `system.ratelimit.degraded` | warning | no | Rate limiter unavailable, requests allowed |
