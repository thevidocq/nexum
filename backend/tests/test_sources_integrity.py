"""Nothing of a source is lost, repeated or undone behind the analyst's back: what is read, what is written, what is kept."""

import asyncio
import datetime as dt
import uuid
from unittest.mock import AsyncMock

import httpx

from app.core.db import session_scope
from app.core.redis import get_redis
from app.ingestion import hold, queue, runner
from app.models import Alarm
from app.sync import outbox
from tests.conftest import make_connector, owner_conn, sign_in
from tests.sentinel_fake import FakeAzure, incident
from tests.test_ai import world
from tests.test_ingestion import q, run, setup
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_source_updates import Source, _setup

H = {"X-Nexum-Client": "web"}


def _exec(sql, *args):
    with owner_conn() as c:
        c.execute(sql, args)


# --- Reading -----------------------------------------------------------------------------------------------

async def test_a_source_that_starts_from_now_reads_what_comes_after():
    tid, org, _ = setup()
    cid = make_connector(tid, org, "FROM-NOW", initial_lookback_hours=0)
    fake = FakeAzure([incident("before", 1, modified_ago=5)])
    assert (await run(cid, fake)).result.created == 0
    fake.incidents.append(incident("after", 2, modified_ago=0))
    await asyncio.sleep(0.01)
    fake.incidents[-1]["properties"]["lastModifiedTimeUtc"] = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    assert (await run(cid, fake)).result.created == 1
    assert [r[0] for r in q("SELECT external_id FROM alarms")] == ["after"]


async def test_a_quiet_source_keeps_its_starting_point_through_a_stop():
    """No record at the first run, then a stop longer than the hours back: what arrived meanwhile is read."""
    tid, org, _ = setup()
    cid = make_connector(tid, org, "QUIET", initial_lookback_hours=1)
    fake = FakeAzure([])
    await run(cid, fake)
    _exec("UPDATE connector_state SET read_from = now() - interval '10 hours' WHERE connector_id = %s", cid)
    fake.incidents = [incident("missed", 1, modified_ago=5 * 60)]
    assert (await run(cid, fake)).result.created == 1


async def test_an_incident_whose_entities_cannot_be_read_does_not_stop_the_others():
    for status in (404, 400):
        _, _, cid = setup() if status == 404 else (None, None, None)
        if cid is None:
            w = q("SELECT tenant_id, organization_id FROM connectors LIMIT 1")[0]
            cid = make_connector(*w, "SECOND")

        class Gone(FakeAzure):
            def handler(self, request, status=status):
                if request.url.path.endswith("/g2/entities"):
                    return httpx.Response(status, json={"error": {"code": "X", "message": "gone"}})
                return super().handler(request)

        fake = Gone([incident("g1", 1, modified_ago=30), incident("g2", 2, modified_ago=20), incident("g3", 3, modified_ago=10)])
        out = await run(cid, fake)
        assert out.status == "succeeded" and out.result.created == 3, status
        without = q("SELECT count(e.id) FROM alarms a LEFT JOIN alarm_entities e ON e.alarm_id = a.id "
                    "WHERE a.external_id = 'g2' AND a.connector_id = %s", cid)
        assert without[0][0] == 0


async def test_an_entity_read_that_fails_leaves_those_already_stored():
    _, _, cid = setup()

    class Later(FakeAzure):
        gone = False

        def handler(self, request):
            if self.gone and request.url.path.endswith("/entities"):
                return httpx.Response(404, json={"error": {"code": "X", "message": "gone"}})
            return super().handler(request)
    fake = Later([incident("k1", 1, modified_ago=30)])
    await run(cid, fake)
    n = q("SELECT count(*) FROM alarm_entities")[0][0]
    fake.gone, fake.incidents = True, [incident("k1", 1, modified_ago=1)]
    assert (await run(cid, fake)).result.updated == 1
    assert n > 0 and q("SELECT count(*) FROM alarm_entities")[0][0] == n
    assert q("SELECT raw FROM alarms")[0][0]["entities"]


async def test_the_hours_back_can_be_changed_until_something_is_read(client):
    tid, org, _ = setup()
    cid = make_connector(tid, org, "EMPTY", initial_lookback_hours=0)
    fake = FakeAzure([])
    await run(cid, fake)
    fake.incidents = [incident("older", 1, modified_ago=5 * 60)]
    from app.core.db import session_scope
    from app.services import connectors
    from app.services.context import system_actor
    async with session_scope("tenant", tid) as db:
        c = await connectors.get_connector(db, tid, cid)
        await connectors.update_connector(db, system_actor(), tid, cid, version=c.version, initial_lookback_hours=24)
        await db.commit()
    assert (await run(cid, fake)).result.created == 1


async def test_a_refused_credential_on_the_entities_still_fails_the_run():
    _, _, cid = setup()

    class Refused(FakeAzure):
        def handler(self, request):
            if request.url.path.endswith("/entities"):
                return httpx.Response(403, json={"error": {"code": "X", "message": "no"}})
            return super().handler(request)

    out = await run(cid, Refused([incident("a", 1)]))
    assert out.status == "failed" and out.result.created == 0


async def test_purged_alarms_do_not_come_back_and_the_new_ones_do(client):
    w = world()
    _exec("DELETE FROM alarms")
    await sign_in(client, "admin@acme.test")
    fake = FakeAzure([incident("a1", 1, modified_ago=30), incident("a2", 2, modified_ago=20)])
    await run(w["k"], fake)
    r = await client.post("/api/v1/settings/data/purge", headers=H, json={"alarms": True})
    assert r.status_code == 200 and r.json()["alarms"] == 2, r.text
    # Seen by the source late, with a change time before the last one read: not one of those deleted.
    fake.incidents.append(incident("late", 3, modified_ago=21))
    out = await run(w["k"], fake)
    assert [r[0] for r in q("SELECT external_id FROM alarms")] == ["late"] and out.result.unchanged == 1
    fake.incidents[1] = incident("a2", 2, modified_ago=1)  # changed in the source: it comes back
    await run(w["k"], fake)
    assert {r[0] for r in q("SELECT external_id FROM alarms")} == {"late", "a2"}


# --- Writing -----------------------------------------------------------------------------------------------

async def _closed(client, comment: str | None = "Closed as benign."):
    """An alarm closed by an approval, whose update waits for the source."""
    w = await _setup(client)
    admin = q("SELECT id FROM users WHERE email = 'admin@acme.test'")[0][0]
    _exec("UPDATE alarms SET state = 'closed', outcome = 'benign', closed_at = now(), owner_id = %s WHERE id = %s",
          admin, w["alarm"])
    async with session_scope("tenant", w["tid"]) as db:
        item = await outbox.add(db, await db.get(Alarm, w["alarm"]), comment=comment, created_label="ana", close="Benign.",
                                outcome="benign")
        await db.commit()
        return w, item.id


async def _reopen(client, w):
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/reopen", headers=H, json={
        "note": "Not benign.", "version": q("SELECT version FROM alarms WHERE id = %s", w["alarm"])[0][0]})
    assert r.status_code == 200, r.text


async def _status(w) -> str:
    async with httpx.AsyncClient(transport=Source().sim, base_url="http://sim") as c:
        base = ("/sentinel/management/subscriptions/s/resourceGroups/r/providers/Microsoft.OperationalInsights/"
                f"workspaces/bo-sentinel/providers/Microsoft.SecurityInsights/incidents/{w['incident']}")
        return (await c.get(base, params={"api-version": "2024-03-01"},
                            headers={"Authorization": "Bearer sim-token"})).json()["properties"]["status"]


async def test_a_closure_not_sent_yet_goes_with_the_reopening(client, simulated):  # noqa: F811
    for state in ("pending", "dead"):
        w, item = await _closed(client) if state == "pending" else (w, item)  # noqa: F821
        if state == "dead":
            _exec("UPDATE alarms SET state = 'closed', outcome = 'benign' WHERE id = %s", w["alarm"])
            _exec("UPDATE outbox SET status = 'dead', payload = payload || '{\"close\": \"Benign.\", \"outcome\": \"benign\"}'")
        await _reopen(client, w)
        [(status, payload)] = q("SELECT status, payload FROM outbox")
        assert status == state and payload == {"comment": "Closed as benign.", "labels": []}
    _exec("UPDATE outbox SET status = 'pending'")
    assert await outbox.deliver(item, transport=Source()) == "sent"  # the comment is still true: it goes
    assert await _status(w) != "Closed"
    said = [r[0] for r in q("SELECT details->>'event' FROM journal_entries WHERE alarm_id = %s ORDER BY created_at", w["alarm"])]
    assert "source_closure_withdrawn" in said


async def test_a_closure_alone_withdrawn_is_nothing_to_send(client, simulated):  # noqa: F811
    w, _ = await _closed(client, comment=None)
    await _reopen(client, w)
    assert q("SELECT count(*) FROM outbox")[0][0] == 0


async def test_a_closure_being_sent_while_the_alarm_is_reopened_is_not_written(client, simulated):  # noqa: F811
    """Taken by the worker before the reopening: looked at again before it is written."""
    w, item = await _closed(client)
    _exec("UPDATE alarms SET state = 'acknowledged', outcome = NULL WHERE id = %s", w["alarm"])
    assert await outbox.deliver(item, transport=Source()) == "sent" and await _status(w) != "Closed"


async def test_a_closure_of_a_closed_alarm_is_written(client, simulated):  # noqa: F811
    w, item = await _closed(client)
    assert await outbox.deliver(item, transport=Source()) == "sent" and await _status(w) == "Closed"


async def test_an_update_that_failed_is_not_one_the_incident_had(client, simulated):  # noqa: F811
    w, item = await _closed(client)
    async with session_scope("tenant", w["tid"]) as db:
        assert await outbox.updated(db, [w["alarm"]]) == {w["alarm"]}
        _exec("UPDATE outbox SET status = 'dead'")
        assert await outbox.updated(db, [w["alarm"]]) == set()


async def test_the_timeline_says_only_what_was_written(client, simulated, monkeypatch):  # noqa: F811
    import dataclasses

    from app.connectors import factory
    w, item = await _closed(client)
    _exec("UPDATE outbox SET payload = payload || '{\"labels\": [\"Duplicate\"]}'")
    real = factory.build_connector

    def without_labels(*a, **k):
        plugin, source = real(*a, **k)
        return dataclasses.replace(plugin, capabilities=dataclasses.replace(plugin.capabilities, push_labels=False)), source

    monkeypatch.setattr(outbox, "build_connector", without_labels)
    assert await outbox.deliver(item, transport=Source()) == "sent"
    details = q("SELECT details FROM journal_entries WHERE details->>'event' = 'source_update_sent'")[0][0]
    assert details["parts"] == ["comment", "closed"] and details["labels"] == []


# --- Keeping ----------------------------------------------------------------------------------------------

async def test_the_records_of_the_imports_are_kept_for_their_days():
    from app.services import retention
    tid, _, cid = setup()
    old, new = uuid.uuid4(), uuid.uuid4()
    for rid, days in ((old, 31), (new, 29)):
        _exec("INSERT INTO connector_runs (id, tenant_id, connector_id, kind, status, started_at, fetched, created, updated, "
              "unchanged, filtered, quarantined, http_calls, rate_limited, retries) VALUES (%s, %s, %s, 'fetch', 'succeeded', "
              "now() - make_interval(days => %s), 0, 0, 0, 0, 0, 0, 0, 0, 0)", rid, tid, cid, days)
        _exec("INSERT INTO connector_errors (tenant_id, run_id, connector_id, ts, operation, error_code, attempt, will_retry) "
              "VALUES (%s, %s, %s, now() - make_interval(days => %s), 'x', 'timeout', 1, false)", tid, rid, cid, days)
        _exec("INSERT INTO ingest_quarantine (tenant_id, connector_id, error, record_key, last_seen_at, ts) VALUES "
              "(%s, %s, 'x', %s, now() - make_interval(days => %s), now() - interval '90 days')", tid, cid, str(rid), days)
    for days, resolved in ((91, True), (91, False), (89, True)):
        _exec("INSERT INTO platform_events (ts, component, severity, event, message, resolved_at) VALUES "
              "(now() - make_interval(days => %s), 'x', 'error', 'x', 'x', CASE WHEN %s THEN now() END)", days, resolved)
    done = await retention.purge(batch=1)
    assert done == {"connector_runs": 1, "connector_errors": 1, "ingest_quarantine": 1, "platform_events": 1}
    assert [r[0] for r in q("SELECT id FROM connector_runs")] == [new]
    assert q("SELECT count(*) FROM connector_errors")[0][0] == q("SELECT count(*) FROM ingest_quarantine")[0][0] == 1
    assert q("SELECT count(*) FROM platform_events WHERE resolved_at IS NULL")[0][0] == 1  # a problem still open is kept


# --- The worker -------------------------------------------------------------------------------------------

async def test_a_worker_told_to_stop_takes_no_other_job(monkeypatch):
    from app.worker import __main__ as worker_mod
    monkeypatch.setattr(worker_mod, "READ_BLOCK_MS", 200)
    monkeypatch.setattr(worker_mod, "parallel_runs", AsyncMock(return_value=1))
    ran, going = [], asyncio.Event()

    async def slow(run_id, **_):
        ran.append(run_id)
        await going.wait()

    monkeypatch.setattr(worker_mod, "run_in_turn", slow)
    r = get_redis()
    first, second = uuid.uuid4(), uuid.uuid4()
    for x in (first, second):
        await queue.enqueue_analysis(r, x)
    w = worker_mod.Worker()
    task = asyncio.create_task(w.run())
    for _ in range(50):
        if ran:
            break
        await asyncio.sleep(0.05)
    w.stopping.set()  # its only slot is taken: the queue waits for it
    await asyncio.sleep(0.5)
    going.set()
    await asyncio.wait_for(task, timeout=5)
    assert ran == [first]


async def test_a_job_cut_by_the_shutdown_is_given_to_another_worker(monkeypatch):
    from app.worker import __main__ as worker_mod
    monkeypatch.setattr(worker_mod, "READ_BLOCK_MS", 200)
    monkeypatch.setattr(worker_mod, "DRAIN_S", 0.3)
    began = asyncio.Event()

    async def endless(_run_id, **_):
        began.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(worker_mod, "run_in_turn", endless)
    r = get_redis()
    await queue.enqueue_analysis(r, uuid.uuid4())
    w = worker_mod.Worker()
    task = asyncio.create_task(w.run())
    await asyncio.wait_for(began.wait(), 5)
    w.stopping.set()
    await asyncio.wait_for(task, timeout=5)
    assert (await r.xpending(queue.AI_STREAM, queue.GROUP))["pending"] == 1 and not w.tasks


async def test_the_lock_of_a_source_is_let_go_only_by_who_holds_it():
    r, cid = get_redis(), uuid.uuid4()
    async with hold.imports_held([cid], 1):
        await r.set(queue.lock_key(cid), "another")  # ours had expired
    assert await r.get(queue.lock_key(cid)) in ("another", b"another")


async def test_a_long_job_does_not_cost_the_scheduler_its_place(monkeypatch):
    from app.scheduler import __main__ as sched_mod
    monkeypatch.setattr(sched_mod, "LOCK_TTL", 1)
    monkeypatch.setattr(sched_mod, "TICK", 0.2)

    async def long() -> dict:
        await asyncio.sleep(2.5)
        return {}

    monkeypatch.setattr(sched_mod, "JOBS", [sched_mod.Job("long", 3600, long)])
    one, two = sched_mod.Scheduler(), sched_mod.Scheduler()
    task = asyncio.create_task(one.run())
    await asyncio.sleep(1.8)
    assert not await two._hold_lock()
    one.stopping.set()
    await asyncio.wait_for(task, 5)


def test_the_time_to_stop_is_the_one_the_container_gives():
    import pathlib

    from app.worker import __main__ as worker_mod
    text = (pathlib.Path(__file__).resolve().parents[2] / "docker-compose.yml").read_text()
    worker = text[text.index("\n  worker:"):text.index("\n  scheduler:")]
    grace = int(worker.split("stop_grace_period: ")[1].split("s")[0])
    assert grace > worker_mod.DRAIN_S


def test_the_overlap_never_goes_before_the_starting_point():
    start = dt.datetime(2026, 1, 1, 12, tzinfo=dt.UTC)
    assert runner.since_of(None, start) == start
    assert runner.since_of("2026-01-01T12:05:00Z", start) == start
    assert runner.since_of("2026-01-01T13:00:00Z", start) == dt.datetime(2026, 1, 1, 12, 50, tzinfo=dt.UTC)
    assert runner.since_of("2026-01-01T13:00:00Z", None) == dt.datetime(2026, 1, 1, 12, 50, tzinfo=dt.UTC)
