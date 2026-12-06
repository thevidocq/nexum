"""Source simulator: deterministic scenarios, the Sentinel emulation driven by the real connector,
the guard when the simulator is off, and load/reset of a simulated tenant."""

from datetime import timedelta

import httpx
import pytest
from simulator import app as sim_app
from simulator import engine, state

from app.core.config import get_settings
from app.ingestion import runner
from app.sim import service as sim
from tests.conftest import make_organization, make_tenant, owner_conn


def q(sql: str, *args):
    with owner_conn() as c:
        return c.execute(sql, args).fetchall()


@pytest.fixture
def simulator(tmp_path, monkeypatch):
    """The simulator app in process, with its state file in a temporary folder, and Nexum pointed at it."""
    monkeypatch.setattr(state, "STATE_FILE", tmp_path / "state.json")
    state.stop()
    monkeypatch.setenv("NEXUM_SIMULATOR_ENABLED", "true")
    get_settings.cache_clear()
    transport = httpx.ASGITransport(app=sim_app.app)
    monkeypatch.setattr(sim, "transport", transport)
    yield transport
    state.stop()
    get_settings.cache_clear()


def test_generation_is_deterministic_and_evolves():
    sc = engine.load("mssp-demo")
    start = engine.now()
    a = engine.Timeline(sc, start).incidents("bo-sentinel", start)
    b = engine.Timeline(sc, start).incidents("bo-sentinel", start)
    assert [i.name for i, _ in a] == [i.name for i, _ in b] and len(a) > 20
    assert [i.number for i, _ in a] == sorted(i.number for i, _ in a)
    # State follows the changes planned for each incident, and nothing changes before creation.
    inc = next(i for i, _ in a if i.changes)
    when, change = inc.changes[0]
    assert inc.state_at(inc.created - timedelta(seconds=1)) is None
    assert inc.state_at(when - timedelta(seconds=1))["status"] == "New"
    after = inc.state_at(when)
    assert after["modified"] == when and all(after[k] == v for k, v in change.items())
    # The scenario declares a malformed record every 45 incidents of BO-SENTINEL.
    assert any(i.malformed for i, _ in a) == any(i.number % 45 == 0 for i, _ in a)


def test_fault_windows_follow_the_scenario():
    sc = engine.load("mssp-demo")
    start = engine.now()
    tl = engine.Timeline(sc, start)
    assert tl.active_fault("osl-sentinel", start + timedelta(hours=1), ("rate_limited",)) is None
    assert tl.active_fault("osl-sentinel", start + timedelta(hours=6, minutes=2), ("rate_limited",)).kind == "rate_limited"
    assert tl.active_fault("osl-sentinel", start + timedelta(hours=6, minutes=5), ("rate_limited",)) is None


def test_invalid_scenarios_are_refused():
    with pytest.raises(engine.ScenarioError):
        engine.load("does-not-exist")
    with pytest.raises(engine.ScenarioError):
        engine.parse({"name": "x", "organizations": [{"code": "A", "name": "A", "domain": "a.example", "users": ["u"],
                                                   "hosts": ["h"], "sources": [{"name": "S", "type": "qradar",
                                                                                "incidents_per_day": 1}]}]})


async def test_load_ingest_status_and_reset(simulator):
    r = await sim.load("mssp-demo", "it")
    assert r.organizations == 3 and r.connectors == 3 and {c.role for c in r.users} == {"tenant_admin", "soc_lead", "analyst"}
    tenant = q("SELECT id, simulated FROM tenants")[0]
    assert tenant[1] is True
    conns = q("SELECT id, name, simulated, config->>'workspace_name' FROM connectors ORDER BY name")
    assert [c[1] for c in conns] == ["BO-SENTINEL", "ENN-SENTINEL", "OSL-SENTINEL"]
    assert all(c[2] for c in conns) and conns[0][3] == "bo-sentinel"

    # The real Sentinel connector reads the simulator: alarms with entities, the malformed record quarantined.
    out = await runner.run_fetch(conns[0][0], job_id="test", transport=simulator)
    assert out.status in ("succeeded", "partial"), out
    alarms = q("SELECT count(*) FROM alarms WHERE connector_id = %s", conns[0][0])[0][0]
    open_in_source = [i for i, s in engine.Timeline(engine.load("mssp-demo"), state.running().started_at)
                      .incidents("bo-sentinel", engine.now()) if s["status"] != "Closed" and not i.malformed]
    assert alarms == len(open_in_source) > 0
    assert q("SELECT count(*) FROM alarm_entities")[0][0] > 0
    assert q("SELECT health FROM connector_state WHERE connector_id = %s", conns[0][0])[0][0] in ("healthy", "degraded")

    st = await sim.status()
    assert st["simulator"]["running"] == "mssp-demo"
    assert st["nexum"][0]["alarms_by_connector"]["BO-SENTINEL"] == alarms

    with pytest.raises(sim.SimError):
        await sim.load("mssp-demo")  # already loaded

    real = make_tenant("Real SOC")
    make_organization(real, "Real organization")
    res = await sim.reset()
    assert res.tenants == ["Simulation – mssp-demo"] and res.simulator_problem is None
    assert q("SELECT name FROM tenants") == [("Real SOC",)]
    assert q("SELECT count(*) FROM alarms")[0][0] == 0 and q("SELECT count(*) FROM journal_entries")[0][0] == 0
    assert q("SELECT count(*) FROM audit_log WHERE tenant_id = %s", tenant[0])[0][0] == 0
    assert q("SELECT action FROM audit_log WHERE tenant_id IS NULL AND action LIKE 'simulator.%%' ORDER BY id") == [
        ("simulator.loaded",), ("simulator.reset",)]
    assert state.running() is None


async def test_simulated_connector_never_runs_with_the_simulator_off(simulator, monkeypatch):
    await sim.load("mssp-demo")
    cid = q("SELECT id FROM connectors WHERE name = 'BO-SENTINEL'")[0][0]
    monkeypatch.setenv("NEXUM_SIMULATOR_ENABLED", "false")
    get_settings.cache_clear()
    out = await runner.run_fetch(cid, job_id="test", transport=simulator)
    assert out.status == "failed"
    assert q("SELECT error_code FROM connector_runs WHERE connector_id = %s", cid) == [("simulator_disabled",)]
    assert q("SELECT health FROM connector_state WHERE connector_id = %s", cid)[0][0] == "failing"
    assert q("SELECT count(*) FROM alarms")[0][0] == 0
    with pytest.raises(sim.SimError):
        await sim.load("mssp-demo")


async def test_emulator_errors_and_pagination(simulator):
    state.start("mssp-demo")
    async with httpx.AsyncClient(transport=simulator, base_url="http://simulator:8090") as c:
        bad = await c.post("/sentinel/login/x/oauth2/v2.0/token", data={"grant_type": "client_credentials"})
        assert bad.status_code == 401
        path = ("/sentinel/management/subscriptions/s/resourceGroups/r/providers/Microsoft.OperationalInsights/"
                "workspaces/bo-sentinel/providers/Microsoft.SecurityInsights/incidents")
        assert (await c.get(path, params={"api-version": "2024-03-01"})).status_code == 401
        auth = {"Authorization": "Bearer sim-token"}
        first = (await c.get(path, params={"api-version": "2024-03-01", "$top": "5"}, headers=auth)).json()
        assert len(first["value"]) == 5 and first["nextLink"].startswith("http://simulator:8090/sentinel/management/")
        second = (await c.get(first["nextLink"], headers=auth)).json()
        assert {i["name"] for i in first["value"]}.isdisjoint(i["name"] for i in second["value"])
        unknown = path.replace("bo-sentinel", "nope")
        assert (await c.get(unknown, params={"api-version": "2024-03-01"}, headers=auth)).status_code == 404
