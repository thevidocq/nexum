"""One fetch run of one connector: pages from the source, stored page by page, recorded in the integration log.

Health and circuit breaker (docs/RELIABILITY.md, *Connector resilience*):
- a successful run makes the connector healthy (degraded if it needed retries, hit rate limits or
  quarantined records);
- a failed run counts a failure; authentication and permission errors, or 3 consecutive failures, make
  it failing, and only a successful run ends that; 5 consecutive failures open the circuit for 5 minutes (the
  scheduler skips it until then, then one run probes the source).
"""

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select, update

from app.cases import duplicates
from app.connectors.base import InvalidRecord
from app.connectors.factory import build_connector
from app.connectors.http import ODD_CONTENT, ConnectorError, ErrorReport, SourceHttp, new_client
from app.core.db import session_scope
from app.core.logging import bind_context, emit, emit_error
from app.ingestion.store import PageResult, existing_for, quarantine, store_page
from app.models import Connector, ConnectorRun, ConnectorState
from app.models import ConnectorError as ConnectorErrorRow
from app.services import platform_events, working

OVERLAP = timedelta(minutes=10)
FAILING_AFTER = 3
CIRCUIT_AFTER = 5
CIRCUIT_OPEN_FOR = timedelta(minutes=5)
# A run stops after this long (between pages); the next run continues from the saved cursor.
MAX_RUN_SECONDS = 300
ABOUT_THE_RECORD = {"not_found", "invalid_response"}  # not the source, nor its credentials
HARD_FAILURES = {"auth_failed", "permission_denied", "not_found", "configuration", "simulator_disabled"}


@dataclass
class RunOutcome:
    run_id: uuid.UUID | None
    status: str
    result: PageResult


def now() -> datetime:
    return datetime.now(UTC)


async def ensure_state(connector: Connector) -> ConnectorState:
    async with session_scope("tenant", connector.tenant_id) as db:
        state = await db.get(ConnectorState, connector.id)
        if state is None:
            state = ConnectorState(connector_id=connector.id, tenant_id=connector.tenant_id, health="unknown")
            db.add(state)
            await db.commit()
        return state


def moment(cursor: str) -> datetime:
    return datetime.fromisoformat(cursor.replace("Z", "+00:00"))


def since_of(cursor: str | None, read_from: datetime | None) -> datetime:
    """What a run reads from: the last change read, less the minutes read again, never before the starting point."""
    if cursor is None:
        return read_from or now()
    since = min(moment(cursor), now()) - OVERLAP
    return max(since, read_from) if read_from else since


async def _starting_point(connector: Connector, state: ConnectorState) -> datetime | None:
    """Fixed at the first run and kept: computed again at each, it would move past what came before the first record."""
    if state.cursor is not None or state.read_from is not None:
        return state.read_from
    start = now() - timedelta(hours=connector.initial_lookback_hours)
    async with session_scope("tenant", connector.tenant_id) as db:
        await db.execute(update(ConnectorState).where(ConnectorState.connector_id == connector.id,
                                                      ConnectorState.read_from.is_(None)).values(read_from=start))
        await db.commit()
    return start


async def _enriched(source, rec: dict) -> tuple[dict, bool]:  # noqa: ANN001
    """The record with what the source gives apart (its entities). One the source cannot give that for (deleted or merged
    meanwhile) is imported without: it never stops the others. The error is in the log of the run. And whether it was read."""
    try:
        return await source.enrich(rec), True
    except ConnectorError as exc:
        if exc.code not in ABOUT_THE_RECORD:
            raise
        return rec, False


async def run_fetch(connector_id: uuid.UUID, job_id: str | None = None,
                    transport: httpx.AsyncBaseTransport | None = None) -> RunOutcome:
    async with session_scope("platform") as db:
        connector = await db.get(Connector, connector_id)
    if connector is None:
        return RunOutcome(None, "skipped", PageResult())
    bind_context(connector_id=connector.id, tenant_id=connector.tenant_id)
    state = await ensure_state(connector)
    if not await working.source_works(connector):
        return RunOutcome(None, "skipped", PageResult())

    started = time.perf_counter()
    async with session_scope("tenant", connector.tenant_id) as db:
        run = ConnectorRun(tenant_id=connector.tenant_id, connector_id=connector.id, job_id=job_id, kind="fetch",
                           status="running", started_at=now(), cursor_before=state.cursor)
        db.add(run)
        await db.commit()
        run_id = run.id
    bind_context(run_id=run_id)
    emit("connector.run.started")

    async def on_error(r: ErrorReport) -> None:
        async with session_scope("tenant", connector.tenant_id) as edb:
            edb.add(ConnectorErrorRow(tenant_id=connector.tenant_id, run_id=run_id, connector_id=connector.id,
                                      operation=r.operation, endpoint=r.endpoint, http_status=r.http_status,
                                      vendor_code=r.vendor_code, error_code=r.error_code, attempt=r.attempt,
                                      will_retry=r.will_retry, message=r.message[:500]))
            await edb.commit()
        if r.error_code == "rate_limited":
            emit("connector.fetch.rate_limited", operation=r.operation, attempt=r.attempt)
        elif r.will_retry:
            emit("connector.fetch.retry", operation=r.operation, attempt=r.attempt, error_code=r.error_code)

    result = PageResult()
    total_fetched = 0
    cursor_after = state.cursor
    failure: ConnectorError | None = None
    client = new_client(transport)
    http = SourceHttp(client=client, on_error=on_error)
    try:
        plugin, source = build_connector(connector, http)
        since = since_of(state.cursor, await _starting_point(connector, state))
        purged = {k: datetime.fromisoformat(v) for k, v in (state.purged or {}).items()}
        async for page in source.fetch(since):
            total_fetched += len(page.records)
            async with session_scope("tenant", connector.tenant_id) as db:
                ids: list[tuple[dict, str | None, datetime | None]] = []
                for rec in page.records:
                    try:
                        ident = source.identify(rec)
                        ids.append((rec, ident.external_id, ident.updated_at))
                    except InvalidRecord as exc:
                        result.quarantined += await quarantine(db, connector, run_id, None, str(exc), rec)
                    except ODD_CONTENT as exc:
                        result.quarantined += await quarantine(db, connector, run_id, None, _odd(exc), rec)
                existing = await existing_for(db, connector.id, [x[1] for x in ids if x[1]])
                normalized = []
                for rec, ext_id, updated_at in ids:
                    known = existing.get(ext_id)
                    seen = known.source_updated_at if known is not None else purged.get(ext_id)
                    if seen is not None and updated_at is not None and updated_at <= seen:
                        result.unchanged += 1
                        continue
                    try:
                        whole, read = await _enriched(source, rec)
                        normalized.append(source.normalize(whole).model_copy(update={"entities_read": read}))
                    except InvalidRecord as exc:
                        result.quarantined += await quarantine(db, connector, run_id, ext_id, str(exc), rec)
                    except ODD_CONTENT as exc:  # one odd record never stops the import of the others
                        result.quarantined += await quarantine(db, connector, run_id, ext_id, _odd(exc), rec)
                created_before, updated_before = len(result.created_ids), len(result.updated_ids)
                await store_page(db, connector, plugin.default_severity_map, normalized, existing, page.cursor, result)
                await _duplicates(db, connector, result.created_ids[created_before:], result.updated_ids[updated_before:])
                await db.execute(update(ConnectorRun).where(ConnectorRun.id == run_id).values(
                    fetched=total_fetched, created=result.created, updated=result.updated, unchanged=result.unchanged,
                    filtered=result.filtered, quarantined=result.quarantined, cursor_after=page.cursor or cursor_after))
                await db.commit()  # the page and its cursor, together
            cursor_after = page.cursor or cursor_after
            if time.perf_counter() - started > MAX_RUN_SECONDS:
                break  # time budget spent; nothing is lost, the cursor is saved
            async with session_scope("platform") as db:
                if not await working.still_read(db, connector.id):
                    break  # turned off or deleted meanwhile
    except ConnectorError as exc:
        failure = exc
    except Exception as exc:  # noqa: BLE001 - recorded as a failed run, never lost
        emit_error("connector.run.failed", exc)
        failure = ConnectorError("internal", f"{type(exc).__name__}: {str(exc)[:200]}")
    finally:
        await client.aclose()

    duration = int((time.perf_counter() - started) * 1000)
    stats = http.stats
    if failure is None:
        status = "partial" if result.quarantined else "succeeded"
        degraded = bool(stats.retries or stats.rate_limited or result.quarantined)
        await _finish(connector, run_id, status, duration, stats, result, None, healthy=not degraded)
        emit("connector.run.completed", duration_ms=duration, fetched=total_fetched, created=result.created,
             updated=result.updated, unchanged=result.unchanged, filtered=result.filtered,
             quarantined=result.quarantined, http_calls=stats.calls)
    else:
        status = "failed"
        await _finish(connector, run_id, status, duration, stats, result, failure, healthy=False)
        if failure.code != "internal":
            emit("connector.run.failed", duration_ms=duration, error_code=failure.code, http_status=failure.http_status,
                 vendor_code=failure.vendor_code, message=failure.message[:300])
    bind_context(connector_id=None, run_id=None)
    return RunOutcome(run_id, status, result)


def _odd(exc: Exception) -> str:
    return f"unexpected content: {type(exc).__name__}: {str(exc)[:300]}"


async def _duplicates(db, connector: Connector, alarm_ids: list[uuid.UUID], updated: list[uuid.UUID]) -> None:
    """Duplicates among the page's new alarms, and those the source changed that are duplicates no more, in a savepoint: a
    failure is logged and never stops the import."""
    if not alarm_ids and not updated:
        return
    try:
        async with db.begin_nested():
            await duplicates.recheck(db, connector, updated)
            await duplicates.detect(db, connector, alarm_ids)
    except Exception as exc:  # noqa: BLE001 - the alarms are imported anyway; duplicate detection is best effort
        emit_error("alarm.duplicate.failed", exc, alarms=len(alarm_ids) + len(updated))


async def _finish(connector: Connector, run_id: uuid.UUID, status: str, duration: int, stats, result: PageResult,
                  failure: ConnectorError | None, healthy: bool) -> None:
    async with session_scope("tenant", connector.tenant_id) as db:
        await db.execute(update(ConnectorRun).where(ConnectorRun.id == run_id).values(
            status=status, finished_at=now(), duration_ms=duration, http_calls=stats.calls,
            rate_limited=stats.rate_limited, retries=stats.retries, ingestion_lag_ms=result.newest_created_lag_ms,
            error_code=failure.code if failure else None, error_message=failure.message[:500] if failure else None))
        state = (await db.execute(select(ConnectorState).where(ConnectorState.connector_id == connector.id)
                                  .with_for_update())).scalar_one_or_none()
        if state is None:
            return  # deleted during the run, with its runs
        before = state.health
        values: dict = {"last_run_at": now()}
        if failure is None:
            values.update(consecutive_failures=0, circuit_open_until=None, last_success_at=now(),
                          last_error_code=None, last_error_message=None,
                          health="healthy" if healthy else "degraded")
            if result.newest_created_lag_ms is not None:
                values["last_ingestion_lag_ms"] = result.newest_created_lag_ms
            if state.circuit_open_until is not None:
                emit("connector.circuit.closed")
        else:
            failures = state.consecutive_failures + 1
            values.update(consecutive_failures=failures, last_error_code=failure.code,
                          last_error_message=failure.message[:500],
                          health="failing" if before == "failing" or failure.code in HARD_FAILURES
                          or failures >= FAILING_AFTER else "degraded")
            if failures >= CIRCUIT_AFTER:
                values["circuit_open_until"] = now() + CIRCUIT_OPEN_FOR
                if state.circuit_open_until is None:
                    emit("connector.circuit.opened", failures=failures)
        # Turned off during the run: this run says nothing on a source no longer read, and opens no problem on it.
        async with session_scope("platform") as pdb:
            if not await working.still_read(pdb, connector.id):
                values |= {"health": before, "circuit_open_until": None}
        await db.execute(update(ConnectorState).where(ConnectorState.connector_id == connector.id).values(**values))
        after = values["health"]
        component = f"connector:{connector.id}"
        if after != before:
            emit("connector.state.recovered" if after == "healthy" else "connector.state.changed", before=before, after=after)
        if after == "failing" and before != "failing":
            await platform_events.open_problem(
                db, component, "connector.state.changed",
                f"Connector {connector.name} is failing: {values.get('last_error_code')}",
                tenant_id=connector.tenant_id, details={"error_code": values.get("last_error_code")})
        elif failure is None:  # whatever its state before: turned off and on again it is "unknown"
            await platform_events.resolve(db, component, "connector.state.changed")
        await db.commit()
