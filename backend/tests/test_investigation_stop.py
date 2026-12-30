"""Stopping an investigation in progress: a queued one ends at once, a running one is cancelled by its worker."""

import asyncio
import uuid

import pytest
from sqlalchemy import text

from app.ai import engine, run_control
from tests.conftest import owner_conn
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_investigation_stages import _setup


async def test_stop_a_queued_investigation(client, simulated):  # noqa: F811
    w = await _setup(client)
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/stop")
    assert r.status_code == 204, r.text
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert (inv["status"], inv["error_code"], inv["review_state"]) == ("failed", "stopped", None)
    assert inv["error_message"]  # who stopped it
    assert await engine.run_analysis(uuid.UUID(run_id)) == "failed"  # the worker no longer takes it
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM audit_log WHERE action = 'investigation.stopped'").fetchone()[0] == 1
    again = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/stop")
    assert again.status_code == 409 and again.json()["error"]["code"] == "investigation_not_running"


async def test_a_running_investigation_is_cancelled_when_asked(monkeypatch):
    monkeypatch.setattr(engine, "STOP_POLL_S", 0.05)
    run_id = uuid.uuid4()
    await run_control.clear(run_id)
    reached = asyncio.Event()

    async def slow_work() -> dict:
        reached.set()
        await asyncio.sleep(60)  # e.g. a wait on Mentis
        return {}

    async def stop_soon() -> None:
        await reached.wait()
        await run_control.request_stop(run_id, "Ada Analyst")

    asyncio.ensure_future(stop_soon())
    with pytest.raises(engine.AnalysisFailed) as exc:
        await asyncio.wait_for(engine._until_stopped(run_id, slow_work()), timeout=5)
    assert exc.value.code == "stopped" and str(exc.value) == "Ada Analyst"
    await run_control.clear(run_id)


async def test_a_run_lost_by_its_worker_ends_as_interrupted(client, simulated):  # noqa: F811
    from app.core.db import session_scope

    w = await _setup(client)
    lost = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running', started_at = now() - interval '10 minutes' WHERE id = %s",
                  (lost,))
    held = uuid.uuid4()  # a run some worker still holds is left alone
    await run_control.renew(held)
    async with session_scope("platform") as db:
        assert await run_control.recover_lost(db) == {"interrupted": 1}
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert (inv["status"], inv["error_code"]) == ("failed", "interrupted")
    journal = (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
    said = [e["details"] for e in (journal["items"] if isinstance(journal, dict) else journal)
            if e["details"].get("event") == "ai_analysis_failed"]
    assert said == [{"event": "ai_analysis_failed", "run_id": lost, "error_code": "interrupted"}]  # once
    await run_control.clear(held)


async def test_a_lost_run_is_ended_after_the_alarm_is_free(client, simulated):  # noqa: F811
    """The alarm before the run, as the worker that ends it: never the two of them each waiting for the other."""
    from app.core.db import session_scope

    w = await _setup(client)
    lost = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running', started_at = now() - interval '10 minutes' WHERE id = %s", (lost,))

    async def recover() -> dict:
        async with session_scope("platform") as db:
            return await run_control.recover_lost(db)

    async with session_scope("platform") as worker:
        await worker.execute(text("SELECT id FROM alarms WHERE id = :a FOR UPDATE"), {"a": w["alarm"]})
        task = asyncio.create_task(recover())
        await asyncio.sleep(0.5)
        assert not task.done()
        # The run is not held meanwhile: the worker ends it, and its result stands.
        await worker.execute(text("SET LOCAL lock_timeout = '1s'"))
        await worker.execute(text("UPDATE ai_runs SET status = 'succeeded', finished_at = now() WHERE id = :r"), {"r": lost})
        await worker.commit()
    assert await task == {"interrupted": 0}


async def test_start_investigations_from_the_queue_selection(client, simulated):  # noqa: F811
    w = await _setup(client)
    other = str(uuid.uuid4())  # not an alarm this analyst can see
    alarm = str(w["alarm"])
    r = await client.post("/api/v1/alarms/bulk", json={"action": "investigate", "alarm_ids": [alarm, alarm, other]})
    assert r.status_code == 200, r.text
    assert r.json()["done"] == 1 and r.json()["skipped"] == {other: "alarm_not_found"}
    again = (await client.post("/api/v1/alarms/bulk", json={"action": "investigate", "alarm_ids": [alarm]})).json()
    assert again == {"done": 0, "skipped": {alarm: "ai_analysis_running"}}
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM ai_runs WHERE kind = 'investigation'").fetchone()[0] == 1


async def test_the_queue_shows_each_alarms_latest_investigation(client, simulated):  # noqa: F811
    w = await _setup(client)
    alarm = str(w["alarm"])
    before = (await client.get("/api/v1/alarms?view=all")).json()["items"]
    assert next(a for a in before if a["id"] == alarm)["investigation"] is None
    await client.post("/api/v1/alarms/bulk", json={"action": "investigate", "alarm_ids": [alarm]})
    after = next(a for a in (await client.get("/api/v1/alarms?view=all")).json()["items"] if a["id"] == alarm)
    assert after["investigation"]["status"] == "queued" and after["investigation"]["open_questions"] == 0
