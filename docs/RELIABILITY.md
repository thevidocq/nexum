# Nexum – Reliability

_Last updated: 2026-12-05. Part of the design; `docs/DESIGN.md` links here._

## Guarantees

1. **No alarm is lost.** Anything a source reports is either stored, or quarantined and visible, never silently dropped.
2. **No alarm is duplicated.** A record delivered again updates the alarm it made.
3. **No change is lost on the way to a SIEM or EDR.** Comments and closures are delivered or end up visible in a dead-letter list with a retry action.
4. **No silent failure.** Every failure ends in a log line, a run/error record and, when people must act, a platform event.
5. **What could not be read is said,** never shown as missing.

## Ingestion

### Exactly-once effect

- Delivery through Redis Streams is at-least-once; the **idempotent upsert** on `(connector_id, external_id)` turns it into an exactly-once effect.
- The connector **cursor is saved in the same database transaction** as the alarms of that page. A crash between pages resumes from the last committed page; nothing is skipped.
- An upsert changes a stored alarm only when the source's `updated_at` (or content hash) is newer: replays and out-of-order pages cannot overwrite newer data.

### Late and missed records

- **Overlap window:** every fetch re-reads a configurable window before the cursor (default 10 minutes), because sources index records late. The upsert absorbs the overlap. The moment the first run reads from is fixed then (`connector_state.read_from`): a source with nothing to give at its first run misses nothing that comes later.
- **Pages by change time, never by position:** a source goes on changing while its pages are read, and an incident that changes leaves its place, so a page counted by position would skip the one at its edge. Sentinel and Splunk are asked, page after page, for what changed from the last change read; SecOps lists its cases by creation, so its list is read whole and the cursor never passes the start of the reading. Every connector is tested with a source that changes between its pages (`backend/tests/test_source_paging.py`); a new connector is added there.

### Malformed records

- Vendor responses are validated with Pydantic models. Unknown fields are kept in `raw` and ignored; a record missing a required field goes to `ingest_quarantine` (with the raw payload and the validation error), counted in the run, visible in the connector's *Errors* tab. One bad record never fails a page.
- **A record whose entities cannot be read** (deleted or merged in the source meanwhile: `not_found`, `invalid_response`) is imported without them, with its error in the connector's log; refused credentials or a source that does not answer still end the run.
- **One record never stops a source:** a record of a shape the plugin does not know (a number where a text is expected) goes to quarantine too. Characters PostgreSQL cannot store (the null character, half a surrogate pair) are replaced by U+FFFD where the source's answer is read.

## Outbound sync (Nexum → SIEM / EDR)

The approved updates of the source incident: the comment and, as the guardrail *Closing on approval* says, the closure with its outcome.

- **Transactional outbox:** the approval (by an analyst, or by the organization's approval policy) writes its update to the `outbox` table **in the same transaction** (`backend/app/sync/outbox.py`). The scheduler's relay (every 5 s) queues due items on the worker stream; if Redis is down, items wait in the table; nothing is lost.
- **Delivery:** a worker claims an item with a conditional update (`pending` → `sending`), so a duplicate job is harmless. Writes are idempotent at the source where the API allows it (Sentinel: the comment is created under the item's id, so a repeated delivery replaces it). An item left in `sending` by a dead worker is recovered after 90 minutes (longer than the slowest delivery, retries and `Retry-After` waits included): a source update returns to `pending` (dead when its attempts are used up, `unknown_outcome`); a playbook run, after 5 minutes, is never started again on its own: it goes to the dead letter as `unknown_outcome`, for the analyst to check the SOAR. Every final write is conditional on the worker's own claim (`sending` with its `claimed_at`), so a late worker never overwrites another's result. An unexpected error while sending is a permanent failure (`internal`): dead letter, journal, platform event; never left in `sending`.
- **Ordering:** the updates of an alarm are sent in order: one waits while an earlier one is pending or sending. So are its playbooks, apart from the updates: a source that is down never holds back a containment.
- **Reopening:** an alarm reopened withdraws, in the same transaction, the closures of its incident not delivered yet, those in the dead letter included; the comment that goes with one stays. One already taken by a worker is looked at again before it is sent. A journal entry says it.
- **Retries:** exponential backoff with jitter (30 s doubling up to 1 h, ±20 %), 10 attempts; HTTP-level retries and `Retry-After` inside each attempt as for every connector call. A write that adds something each time it arrives (a Splunk or SecOps comment, `once=True` in `app/connectors/http.py`) is not repeated inside the attempt after a timeout or a server error, because the source may have done it: the next attempt first looks for its reference there.
- **Dead letter:** after the last attempt, or at once for a permanent error (`permission_denied`, `not_found`, `invalid_response`, `not_supported`, `configuration`), the item becomes `dead`: the alarm's journal gets a `sync` entry ("Update not sent to …: permission_denied"), a platform event opens for the connector (resolved by the next successful update), and the investigation offers *Send again* (permission `alarm.handle`).
- **Records:** `source.update.sent`, `source.update.failed` and `source.update.resent` have their audit records; `source.update.queued` and `source.update.retry` are logged.
- **SOAR playbooks** (kind `playbook_run`) use the same table, relay, claim and ordering, with one difference: **no automatic retry**. Starting a playbook is not idempotent and a timeout does not tell whether the SOAR received it, so any failure goes to the dead letter at once (journal entry, platform event for the integration, `playbook.run.failed`). What the client saw decides what is said: refused, or never left, is *not started*; sent without a readable answer (timeout, cut connection, 5xx, an answer that is not JSON) is `unknown_outcome`, and the analyst checks the SOAR before *Start again* (`playbook.run.resent`). Only a start that found no free place among the calls (nothing left) is tried again, every 20 s, up to 10 times.

## Connector resilience

| Mechanism | Rule |
| --- | --- |
| Timeouts | Connect 5 s, read 30 s per call, 5 min per run (per connector type, configurable) |
| Retries | On network errors, timeouts, 429 and 5xx; never on 4xx other than 429 |
| Rate limits | `Retry-After` honoured, else backoff |
| Circuit breaker | Opens after 5 consecutive failed runs; probes every 5 min (half-open); closes on success |
| Authentication | Tokens cached until expiry and refreshed proactively; an `auth_failed` stops retries and marks the connector failing |
| Isolation | Per-connector concurrency limit (1 fetch run at a time); one slow source never delays another |
| Pagination | Pages by change time; each page committed with its cursor (see above) |

### Connector health

| State | Condition |
| --- | --- |
| `healthy` | Last run succeeded and the last success is within 3 × poll interval |
| `degraded` | Retries, rate limiting, partial runs or quarantined records in the last hour |
| `failing` | Circuit open, authentication failed, or no success for 3 × poll interval (**staleness**: scheduler job `check_stale_connectors`, every minute, at least 15 minutes, counted from the last success or the last change of the connector, its organization or its tenant; not for those turned off; error code `stale`, platform event; a successful run resolves it). A run abandoned by a dead worker counts as a failure (`abandoned`) |
| `disabled` | Switched off by an admin: not read, queried or written to (DESIGN, *Turned off*) |

A state change is a platform event. Staleness matters most: a connector that returns nothing is indistinguishable from a quiet organization, so "no successful run" alarms on its own.

## Platform services

| Failure | Behaviour |
| --- | --- |
| PostgreSQL unavailable | `api` readiness fails, requests get 503 with a clear message; workers stop consuming (jobs stay pending in Redis) |
| Redis unavailable | API keeps serving reads and writes; events and sync jobs wait in the outbox; ingestion pauses and resumes from the saved cursors |
| Worker killed mid-job | Job not acknowledged; reclaimed by another worker after the idle timeout (`XAUTOCLAIM`); idempotent processing makes the retry safe. An investigation is not repeated by itself: it ends as interrupted (`recover_lost`, every minute: started at least 2 minutes before and no longer held by a worker), is written in the timeline with the reason, and the analyst starts it again |
| AI model silent, disconnected or answering 5xx | The same turn is asked again, its work so far kept: 4 attempts, 5 s, 15 s and 45 s apart. Replies are streamed, so the limit is on silence, not on length: 2 minutes at the first attempt, then 4 and 5 after each silence (`app/ai/engine.py`, `llm.SILENCE_S`). An analyst can stop the run meanwhile. If all fail before a verdict, the investigation fails with the reason; while a verdict was being revised, the earlier one stands, with the issue `not_revised` (the steps it does not consider) and *Requires an analyst* |
| Scheduler restarted | Leadership via Redis lock with TTL; a second scheduler stays passive |
| Scheduler busy with a long job | The leadership and the heartbeat are renewed apart from the jobs: a long one never costs them |
| Deploy / restart | Graceful shutdown: stop taking jobs, 60 s to finish the current ones (the worker's container is given 75), the others are not acknowledged and go to another worker; a queued investigation stays queued |

- Every container has `restart: unless-stopped`; `web`, `api`, `postgres` and `redis` a healthcheck, the worker and the scheduler a heartbeat shown in *System status*.
- Database: constraints enforce what code assumes (foreign keys, `CHECK` on states and severities, unique keys); never rely on the application alone.

## User interface

- **Reads:** TanStack Query, retried 3 times with backoff, then the error is shown. A page that already has its data stays when a refresh fails for a passing reason. What could not be read never looks like something missing: an alarm whose investigations cannot be read is not shown as one never investigated.
- **Real time:** pages ask again at an interval, short while something is going on (an investigation, an update of the source), long otherwise. There is no push channel.
- **Writes:** never retried automatically. Creating a note, a case or a source carries an **`Idempotency-Key`** header (kept 24 h server-side: a replay returns the original result, the same key with other content is refused with 422). The same write asked again before its answer (a double click) is sent once (`frontend/src/api/client.ts`).
- **Conflicts:** after a 409 the page says that somebody else changed the item and reads it again, so that the next try is on the new version; what was being written stays in the form.
- **Server unreachable at the start:** the page says so and asks again every 5 seconds. It is not a session that ended: the sign-in page shows only when the server says that nobody is signed in.
- **Another account in the same browser:** when the session passes to another user, everything read for the one before is dropped.
- **Errors:** an error boundary per page (one broken widget does not blank the app); every error message shows the `request_id`; forms keep their input on failure.
- **Drafts:** unsent note text is kept locally, per alarm, until sent.

## Data safety

- **Backups:** `backup.sh` (the database, `.env`, checksums; read again to its end; encrypted if asked), restored by `restore.sh` ([`INSTALL.md`](../INSTALL.md)). Tried at every change of the code: the build loses every volume, restores, compares the counts and verifies the audit chains.
- **Audit chain:** checked every day by the scheduler, and with `python -m app.cli audit-verify`.
- **Migrations:** Alembic, backward-compatible (expand, migrate, contract over two releases), tested up and down in CI on a copy of realistic data.

## Testing

| Level | What |
| --- | --- |
| Unit | Domain rules: state machine, permissions, severity, normalisation |
| Integration | API, workers and scheduler jobs against a real PostgreSQL and Redis, row-level security included; one suite of adversarial tests on every route |
| Connector contract | Every connector against the simulator's vendor API (pages that change while they are read, malformed records, nothing to read); the errors of a source (401, 403, 429, 500) on the client all of them share |
| Interface | Unit tests of its rules; the guide's flows and names checked against the application |

## Service level objectives

| Objective | Target |
| --- | --- |
| API availability (monthly) | 99.9 % |
| API p95 latency, queue and detail | < 300 ms |
| Ingestion lag p95, healthy connector | < poll interval + 10 s |
| Outbound sync delivered p95 | < 60 s |
| Alarms lost | 0 |
