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
| `tenant_id`, `customer_id`, `user_id`, `connector_id`, `alarm_id`, `incident_id` | Request / job context | Every record where they apply |

- The UI shows the `request_id` in every error message ("Error code: 7f3a9c21"), so a user's report leads straight to the log lines.
- Context is bound once (structlog `contextvars`) at the edge of a request or job; code never passes identifiers by hand to the logger.

## Application log

### Format

One JSON object per line, UTF-8, on stdout. Docker rotates the files (`max-size`, `max-file`); forwarding is optional (see *Forwarding*).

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
  "customer_id": "c_01JE…",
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
- Raw alarm payloads and entities (user names, host names, IPs of customers) are stored in the database, not in the application log. Log lines refer to them by `alarm_id`.
- A redaction filter on the logger replaces any value matching secret patterns (bearer tokens, JWTs, private keys) with `[REDACTED]`, as a second barrier.

### Frontend errors

- React error boundaries and failed requests send a report to `POST /api/v1/client-errors` (rate-limited per session): route, build version, `request_id` of the failing call, error type and message, browser. Logged as `ui.error.reported`.

## Audit log

### What is recorded

Every authentication event, every change to tenants, customers, users, roles, scopes, connectors, Mentis settings, SLA policies and tenant settings, and every action on alarms and incidents (ownership, state, outcome, journal entry, analysis save, merge, reopen, Mentis request). Permission denials are recorded too.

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

- **Append-only:** the application database role has `INSERT` and `SELECT` only on `audit_log`; no `UPDATE`, no `DELETE`. Retention purge runs as a separate role.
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

One row per failed exchange: `run_id`, time, operation, endpoint path (no query string with secrets), HTTP status, vendor error code, normalised `error_code` (`auth_failed`, `permission_denied`, `rate_limited`, `timeout`, `server_error`, `invalid_response`, `network`), attempt number, will-retry flag.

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

- **Audit log → customer or SOC SIEM:** per tenant, syslog RFC 5424 over TLS or CEF; delivery through the outbox with retries, so a SIEM outage delays but never loses records.
- **Application log:** any Docker logging driver, or a log shipper reading the JSON lines; nothing in Nexum depends on it.

## Retention

| Record | Default | Setting |
| --- | --- | --- |
| Application log | Docker rotation (20 MB × 5 per container) | Environment |
| Audit log | 365 days | Platform minimum, tenant may extend |
| `connector_runs`, `connector_errors` | 30 days | Tenant setting |
| `ingest_quarantine` | 30 days | Tenant setting |
| Platform events | 90 days | Platform setting |
| Client error reports | Application log rotation | — |

Purges run in the scheduler, in batches, and are themselves logged (`retention.purge.completed`).

## Event reference

Initial catalogue. The test in `backend/tests/test_event_catalogue.py` keeps this table and `events.py` identical.

| Event | Level | Audit | Meaning |
| --- | --- | --- | --- |
| `auth.login.succeeded` | info | yes | Password and second factor accepted, session created |
| `auth.login.failed` | warning | yes | Wrong password or code (reason in `reason`) |
| `auth.login.locked` | warning | yes | Account locked after repeated failures |
| `auth.mfa.enrolled` | info | yes | TOTP activated |
| `auth.mfa.reset` | info | yes | Admin reset a user's second factor |
| `auth.session.revoked` | info | yes | Session ended by user, admin or password change |
| `auth.password.changed` | info | yes | |
| `auth.password.reset_requested` | info | yes | |
| `access.denied` | warning | yes | Permission check failed (`permission` field) |
| `tenant.created` / `.updated` / `.suspended` | info | yes | |
| `customer.created` / `.updated` / `.deleted` | info | yes | |
| `user.invited` / `.updated` / `.disabled` / `.deleted` | info | yes | |
| `user.role.changed` / `user.scope.changed` | info | yes | |
| `settings.changed` | info | yes | Tenant or platform setting (`key` field) |
| `connector.created` / `.updated` / `.deleted` / `.enabled` / `.disabled` | info | yes | |
| `connector.test.succeeded` / `.failed` | info / warning | yes | |
| `connector.run.started` | debug | no | |
| `connector.run.completed` | info | no | Counts in fields |
| `connector.run.failed` | error | no | |
| `connector.fetch.rate_limited` | warning | no | `retry_after_s` field |
| `connector.fetch.retry` | warning | no | |
| `connector.record.quarantined` | warning | no | Malformed vendor record kept for inspection |
| `connector.circuit.opened` / `.closed` | warning / info | no | Also a platform event |
| `connector.state.changed` | warning | no | healthy / degraded / failing; also a platform event |
| `connector.reconciliation.mismatch` | warning | no | Source and Nexum counts differ; gap re-fetched; also a platform event |
| `sync.job.failed` | warning | no | Outbound sync attempt failed, will retry |
| `sync.job.dead_lettered` | error | no | Gave up after max attempts; also a platform event |
| `sync.job.retried` | info | yes | Dead-letter job retried by a user |
| `alarm.created` | info | no | New alarm stored (`source` field) |
| `alarm.updated_from_source` | info | no | |
| `alarm.linked` | info | yes | Same detection from another source linked |
| `alarm.ownership.taken` / `.released` / `.assigned` | info | yes | |
| `alarm.ownership.conflict` | info | no | Another analyst took it first (409) |
| `alarm.version.conflict` | info | no | Stale write rejected (409) |
| `alarm.state.changed` | info | yes | `from`, `to` |
| `alarm.closed` / `.reopened` | info | yes | `outcome` |
| `alarm.sla.breached` | warning | yes | `kind` = acknowledge / resolve |
| `journal.entry.added` | info | yes | `type`, `sync`, `customer_visible` |
| `analysis.saved` | info | yes | |
| `incident.created` / `.updated` / `.closed` / `.alarm_added` | info | yes | |
| `mentis.request.completed` / `.failed` | info / warning | yes | `kind` = chat / triage |
| `ws.connected` / `ws.disconnected` | debug | no | |
| `ws.resync` | info | no | Client caught up after reconnect |
| `ui.error.reported` | warning | no | Frontend error report |
| `audit.chain.verified` / `.broken` | info / critical | no | |
| `retention.purge.completed` | info | no | |
| `system.startup` / `system.shutdown` | info | no | `version` |
| `system.migration.applied` | info | no | |
| `system.dependency.unavailable` | critical | no | Database or Redis unreachable |
