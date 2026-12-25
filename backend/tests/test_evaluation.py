"""The evaluation of the investigations: ten alarms whose truth is known, their logs, and the comparison."""

import uuid
from collections import Counter
from datetime import timedelta

import httpx
from simulator import engine, kql, logs, state
from simulator import evaluation as cases

from app import cli
from app.ai import engine as ai_engine
from app.ai import runs as inv_runs
from app.sim import evaluation
from app.sim import service as sim
from tests.conftest import owner_conn, sign_in
from tests.test_ai import _provider
from tests.test_investigation import Fakes
from tests.test_simulator import simulator  # noqa: F401  (fixture)


def _logs():
    now = engine.now()
    key = cases.key_for(now)
    return key, cases.timeline(key), logs.tables(cases.timeline(key), key, now), now


def test_ten_alarms_each_on_its_own():
    key, tl, _, now = _logs()
    found = [i for i, _ in tl.incidents(key, now)]
    assert len(found) == 10 and Counter(i.expected for i in found) == {"malicious": 5, "authorized": 5}
    for what in ("host", "user", "ip_internal", "hash"):
        assert len({i.values[what] for i in found}) == 10, what
    assert all(now - timedelta(hours=11) < i.created < now - timedelta(minutes=60) for i in found)
    assert [a["incident"] for a in cases.answers(key)] == [i.name for i in found]
    assert cases.timeline("bo-sentinel") is None is cases.timeline("oma-sentinel-999999999999")
    assert "eval" not in key and not any(w in i.name for i in found for w in ("eval", "attack"))  # the model may read them


def test_their_logs_are_whole_and_decide():
    key, tl, rows, now = _logs()
    schemas = {name: [c for c, _ in cols] for name, cols in logs.SCHEMAS.items()}
    for table, found in rows.items():
        for r in found:
            assert set(r) <= {*schemas[table], "Timestamp"} and r["TimeGenerated"] <= now, table

    def count(query):
        out = kql.run(query + " | count", rows, now, schemas)[1]
        return out[0]["Count"]

    assert count('OfficeActivity | where Operation == "New-InboxRule"') == 2  # the two stolen accounts only
    assert count('SigninLogs | where IPAddress == "45.130.8.19" and AppDisplayName == "VPN Gateway"') == 4
    assert count('DeviceProcessEvents | where InitiatingProcessFileName == "ccmexec.exe"') == 30
    assert count('DeviceProcessEvents | where DeviceName == "OMA-WS-024" and ProcessCommandLine has "schtasks"') == 1
    assert count('DeviceLogonEvents | where DeviceName == "OMA-RDS01" and AccountName == "administrator"'
                 ' and ActionType == "LogonSuccess"') == 1
    assert count('AuditLogs | where OperationName == "Reset user password"') == 1
    assert count('OfficeActivity | where Operation == "FileSyncDownloadedFull"') == 310
    assert count('DeviceProcessEvents | where AccountName == "svc_vulnscan"') == 3
    for inc, _ in tl.incidents(key, now):  # as many events as the alarm says
        if inc.template.key == "brute_force":
            assert count(f'DeviceLogonEvents | where DeviceName == "{inc.values["host"]}" and ActionType == "LogonFailed"') \
                == int(inc.values["count"])


async def test_start_report_and_remove(client, simulator, monkeypatch, capsys):  # noqa: F811
    queued = []

    async def enqueue(run_id):
        queued.append(run_id)

    monkeypatch.setattr(inv_runs, "enqueue", enqueue)
    assert await cli.eval_command("start") == 1 and "sim load" in capsys.readouterr().err
    loaded = await sim.load("mssp-demo", "it")
    assert await cli.eval_command("report") == 1 and await cli.eval_command("start") == 1
    assert "no language model" in capsys.readouterr().err
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM organizations").fetchone()[0] == 3  # nothing left behind
    await sign_in(client, loaded.users[0].email, loaded.users[0].password)
    pid = await _provider(client)
    v = (await client.get("/api/v1/ai/settings")).json()["version"]
    r = await client.patch("/api/v1/ai/settings", json={"version": v, "sections": {"provider": {"provider_id": pid}}})
    assert r.status_code == 200, r.text

    assert await cli.eval_command("start") == 0 and "10 investigations started" in capsys.readouterr().out
    assert len(queued) == 10 and state.running().scenario.name == "mssp-demo"  # the scenario goes on
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM alarms WHERE case_id IS NOT NULL OR duplicate_of IS NOT NULL").fetchone()[0] == 0
        alarm = dict(c.execute("SELECT r.id, a.external_ref FROM ai_runs r JOIN alarms a ON a.id = r.alarm_id").fetchall())
    by_ref = {ref: rid for rid, ref in alarm.items()}

    class Attack(Fakes):  # finds an attack everywhere
        pass

    class Unsure(Fakes):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            got = await super().handle_async_request(request)
            if request.url.host != "llm.local":
                return got
            return httpx.Response(200, text=got.text.replace("true_positive_malicious", "undetermined"))

    for ref, model in (("#2101", Attack()), ("#2102", Attack()), ("#2103", Unsure())):
        assert await ai_engine.run_analysis(uuid.UUID(str(by_ref[ref])), transport=model) == "succeeded"
    name, _, lines = await evaluation.report()
    assert name.startswith("Officine Adriatiche") and len(lines) == 10
    assert [x.result for x in lines[:4]] == ["right", "wrong", "undecided", "waiting"]
    assert lines[1].confidence == 82 and "VPN" in lines[1].why
    assert await cli.eval_command("report") == 0
    out = capsys.readouterr().out
    assert "Right 1 of 10. Wrong 1, undecided 1, failed 0, still to finish 7." in out

    assert await cli.eval_command("remove") == 0
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM organizations").fetchone()[0] == 3
        assert c.execute("SELECT count(*) FROM alarms").fetchone()[0] == 0
    assert await cli.audit_verify() == 0
