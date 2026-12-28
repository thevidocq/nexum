"""The queue of the investigations: which one starts next, and the place the pages show."""

import uuid

import pytest

from app.ai import engine, runs, turns
from tests.conftest import make_alarm, owner_conn, sign_in
from tests.test_ai import world
from tests.test_case_analyses import Agent, _mixed, _runs, _start
from tests.test_investigation import simulated  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def _platform():
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'failed', finished_at = now() WHERE status IN ('queued', 'running')")
    yield
    with owner_conn() as c:
        c.execute("DELETE FROM ai_settings WHERE level = 'platform'")
        c.execute("UPDATE ai_runs SET status = 'failed', finished_at = now() WHERE status IN ('queued', 'running')")


async def test_a_job_starts_the_first_of_the_queue(client, monkeypatch):
    """The job of the last one asked for gets the free place first: the first asked for starts, the other goes back."""
    w = world()
    await sign_in(client, "admin@acme.test")
    with owner_conn() as c:
        connector = c.execute("SELECT connector_id FROM alarms WHERE id = %s", (w["alarm"],)).fetchone()[0]
    ids = []
    for alarm in (w["alarm"], make_alarm(w["tid"], w["bo"], connector, "Second", "high", minutes_ago=1)):
        r = await client.post(f"/api/v1/alarms/{alarm}/investigations", json={})
        assert r.status_code in (200, 201, 202), r.text
        ids.append(uuid.UUID(r.json()["id"]))
    [shown] = (await client.get(f"/api/v1/alarms/{alarm}/investigations")).json()
    assert shown["queue"] == {"position": 2, "total": 2}
    started, back = [], []

    async def run_analysis(run_id, transport=None):
        started.append(run_id)
        return "succeeded"

    async def enqueue(run_id):
        back.append(run_id)
    monkeypatch.setattr(engine, "run_analysis", run_analysis)
    monkeypatch.setattr(runs, "enqueue", enqueue)
    await engine.run_in_turn(ids[1])
    assert started == [ids[0]] and back == [ids[1]]


async def test_the_analyses_of_a_case_have_their_place(client, simulated, monkeypatch):  # noqa: F811
    """They join the queue also when no place is free, in the case's order; the case's run has a place after them."""
    w, a, case = await _mixed(client)
    lead = await _start(client, a["Travel"])
    assert await engine.run_in_turn(lead) == "waiting"

    async def page():
        [run] = [r for r in (await client.get(f"/api/v1/cases/{case}/investigations")).json() if r["id"] == str(lead)]
        return run
    run = await page()
    n = len(run["analyses"])
    assert n > 1 and run["queue"] is None
    assert sorted(x["queue"]["position"] for x in run["analyses"]) == list(range(1, n + 1))
    assert {x["queue"]["total"] for x in run["analyses"]} == {n}
    first = min(run["analyses"], key=lambda x: x["queue"]["position"])
    assert first["alarm_id"] == str(a["Travel"])  # that of its main alarm
    places = await turns.places([uuid.UUID(x["run_id"]) for x in run["analyses"]])
    assert len(places) == n
    for x in sorted(run["analyses"], key=lambda x: x["queue"]["position"]):
        await engine.run_analysis(uuid.UUID(x["run_id"]), transport=Agent())
    run = await page()
    assert all(x["queue"] is None for x in run["analyses"]) and run["queue"] == {"position": 1, "total": 1}
    assert {r["status"] for r in _runs() if r["id"] != lead} == {"succeeded"}
