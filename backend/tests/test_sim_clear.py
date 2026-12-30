"""`sim clear`: alarms, investigations and cases go, what a person set up stays, and the recent alarms come back."""

import uuid

import pytest

from app import cli
from app.core.db import session_scope
from app.core.redis import get_redis
from app.ingestion import queue, runner
from app.models import AiRun, AiSettings, LlmProvider
from app.sim import clear as clearing
from app.sim import service as sim
from tests.conftest import owner_conn
from tests.test_simulator import q, simulator  # noqa: F401  (fixture)

# Everything but what hangs from an alarm or a case, and what every import and command writes: no table left out.
CLEARED = {"alarms", "alarm_entities", "journal_entries", "ai_runs", "investigation_steps", "outbox", "guardrail_events", "cases",
           "case_exclusions", "case_merge_proposals", "connector_state", "audit_log", "alembic_version"}


def run_sql(sql, *args):
    with owner_conn() as c:
        c.execute(sql, args)
        c.commit()


def kept():
    tables = [t for (t,) in q("SELECT tablename FROM pg_tables WHERE schemaname = 'public'") if t not in CLEARED]
    assert {"tenants", "organizations", "users", "connectors", "ai_settings", "llm_providers", "integrations"} <= set(tables)
    return {t: sorted(map(repr, q(f"SELECT * FROM {t}"))) for t in tables}  # noqa: S608


async def _loaded(transport):
    await sim.load("mssp-demo", "it")
    for (cid,) in q("SELECT id FROM connectors ORDER BY name"):
        await runner.run_fetch(cid, job_id="t", transport=transport)
    return q("SELECT id, tenant_id, organization_id FROM alarms ORDER BY created_at LIMIT 1")[0]


async def _run(alarm, status):
    async with session_scope("platform") as db:
        i = uuid.uuid4()
        db.add(AiRun(id=i, investigation_id=i, tenant_id=alarm[1], organization_id=alarm[2], alarm_id=alarm[0],
                     kind="investigation", mode="hybrid", trigger="manual", status=status, requested_label="t"))
        await db.commit()


async def _set_up(alarm):
    """What a person sets up in the tenant."""
    async with session_scope("platform") as db:
        db.add(LlmProvider(tenant_id=alarm[1], name="Mine", kind="openai_compatible", model="m", endpoint="http://llm.local"))
        db.add(AiSettings(level="organization", tenant_id=alarm[1], organization_id=alarm[2],
                          data={"limits": {"max_queries": 9}}))
        await db.commit()


async def test_the_configuration_stays_and_the_alarms_come_back(simulator):  # noqa: F811
    alarm = await _loaded(simulator)
    await _run(alarm, "succeeded")
    await _set_up(alarm)
    run_sql("INSERT INTO cases (id, tenant_id, organization_id, title, subjects, reason, severity, alarm_count, version) VALUES"
            " (gen_random_uuid(), %s, %s, 'x', '[]', 'manual', 'high', 1, 1)", alarm[1], alarm[2])
    run_sql("UPDATE alarms SET case_id = (SELECT id FROM cases WHERE title = 'x') WHERE id = %s", alarm[0])
    before, n = kept(), q("SELECT count(*) FROM alarms")[0][0]
    audit = q("SELECT count(*) FROM audit_log")[0][0]

    assert await cli.sim_command(cli.argparse.Namespace(sim_command="clear")) == 0
    for table in ("alarms", "alarm_entities", "journal_entries", "ai_runs", "cases"):
        assert q(f"SELECT count(*) FROM {table}")[0][0] == 0, table  # noqa: S608
    assert kept() == before
    assert q("SELECT count(*) FROM audit_log")[0][0] == audit + 1  # nothing removed from the chain
    assert q("SELECT tenant_id FROM audit_log WHERE action = 'simulator.cleared'") == [(alarm[1],)]
    assert q("SELECT count(*) FROM connector_state WHERE cursor IS NOT NULL")[0][0] == 0
    assert await cli.audit_verify() == 0

    for (cid,) in q("SELECT id FROM connectors"):
        assert not await get_redis().exists(queue.lock_key(cid))
        await runner.run_fetch(cid, job_id="t", transport=simulator)
    assert abs(q("SELECT count(*) FROM alarms")[0][0] - n) <= 1  # one can be raised or closed meanwhile


@pytest.mark.parametrize("code", ["OMA-1225-1825", "COR-1225-1825"])  # of the alarms, of the cases
async def test_the_evaluations_and_real_sources_are_not_touched(simulator, code):  # noqa: F811
    alarm = await _loaded(simulator)
    total = q("SELECT count(*) FROM alarms")[0][0]
    names = {n: q("SELECT count(*) FROM alarms a JOIN connectors c ON c.id = a.connector_id WHERE c.name = %s", n)[0][0]
             for n in ("BO-SENTINEL", "ENN-SENTINEL")}
    run_sql("UPDATE connectors SET simulated = false WHERE name = 'BO-SENTINEL'")
    run_sql("UPDATE organizations SET code = %s, description = %s WHERE id = (SELECT organization_id FROM connectors"
            " WHERE name = 'ENN-SENTINEL')", code, clearing.evaluation.MARK)
    r = await clearing.clear()
    assert r.sources == 1 and r.alarms == total - sum(names.values())
    left = q("SELECT c.name, count(*) FROM alarms a JOIN connectors c ON c.id = a.connector_id GROUP BY 1 ORDER BY 1")
    assert dict(left) == names and alarm


async def test_refused_while_something_works_on_them(simulator, monkeypatch):  # noqa: F811
    with pytest.raises(sim.SimError, match="No scenario"):
        await clearing.clear()
    alarm = await _loaded(simulator)
    n = q("SELECT count(*) FROM alarms")[0][0]
    await _run(alarm, "running")
    with pytest.raises(sim.SimError, match="1 investigations"):
        await clearing.clear()
    run_sql("DELETE FROM ai_runs")
    monkeypatch.setattr(clearing, "IMPORT_WAIT_S", 1)
    cid = q("SELECT id FROM connectors ORDER BY name DESC LIMIT 1")[0][0]
    await get_redis().set(queue.lock_key(cid), "worker")
    with pytest.raises(sim.SimError, match="import is still running"):
        await clearing.clear()
    assert await get_redis().get(queue.lock_key(cid)) in ("worker", b"worker")  # the worker's lock is left alone
    assert q("SELECT count(*) FROM alarms")[0][0] == n
