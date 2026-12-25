"""Splunk Enterprise Security connector, driven against its emulation in the source simulator: notables imported
with their review state, the SPL read-only guard, queries with the organization's limits, the schema, approved
comments (once) and closing."""

from datetime import timedelta

import pytest
from connectors.splunk import PLUGIN, spl
from simulator import engine, state
from simulator import splunk as sim_splunk

from app.connectors.base import InvalidQuery
from app.connectors.http import SourceHttp, new_client
from app.core.db import session_scope
from app.ingestion import runner
from app.investigation.source_query import run_query
from app.models import Alarm
from app.services.context import system_actor
from tests.test_simulator import q, simulator  # noqa: F401  (fixture)


def connector(transport, key: str = "osl-splunk"):
    endpoints = {n: f"http://simulator:8090/splunk/{n}" for n in PLUGIN.endpoints}
    return PLUGIN.factory({"base_url": "https://splunk.example.com:8089"}, {"token": key},
                          SourceHttp(client=new_client(transport)), endpoints)


def test_spl_guard_allows_reads_of_named_indexes_only():
    assert spl.indexes("index=edr_logon ActionType=LogonFailed | stats count by DeviceName") == ["edr_logon"]
    assert spl.indexes('search index="o365" OR index=azure_signin | head 5') == ["azure_signin", "o365"]
    assert spl.indexes("index IN (edr_file, edr_process) | table _time FileName") == ["edr_file", "edr_process"]
    with pytest.raises(InvalidQuery, match="Not an SPL query"):
        spl.indexes("SELECT * FROM edr_logon WHERE RemoteIP = '10.0.0.1'")
    for bad in ("", "sourcetype=WinEventLog", "index=* | head 1", "| inputlookup users.csv",
                "index=edr_logon | outputlookup stolen.csv", "index=edr_logon | delete",
                "index=edr_logon | rest /services/server/info", "index=a [search index=b | fields user]",
                "index=edr_logon | sendemail to=x@evil.example"):
        with pytest.raises(InvalidQuery):
            spl.indexes(bad)
    assert spl.search_text("index=a | head 1") == "search index=a | head 1"
    assert spl.search_text("search index=a") == "search index=a"


async def test_notables_are_imported_with_entities_and_quarantine(simulator):  # noqa: F811
    from app.sim import service as sim
    await sim.load("mssp-multi")
    cid, key = q("SELECT id, secrets_enc IS NOT NULL FROM connectors WHERE name = 'OSL-SPLUNK'")[0]
    assert key
    out = await runner.run_fetch(cid, job_id="test", transport=simulator)
    assert out.status in ("succeeded", "partial"), out
    tl = state.running()
    open_in_source = [i for i, s in tl.incidents("osl-splunk", engine.now())
                      if s["status"] != "Closed" and not i.malformed]
    assert q("SELECT count(*) FROM alarms WHERE connector_id = %s", cid)[0][0] == len(open_in_source) > 0
    row = q("SELECT external_id, source_severity, title FROM alarms WHERE connector_id = %s LIMIT 1", cid)[0]
    assert "@@notable@@" in row[0] and row[1] in ("high", "medium", "low", "informational") and row[2]
    assert q("SELECT count(*) FROM alarm_entities e JOIN alarms a ON a.id = e.alarm_id WHERE a.connector_id = %s",
             cid)[0][0] > 0
    malformed = [i for i, _ in tl.incidents("osl-splunk", engine.now()) if i.malformed]
    assert malformed and q("SELECT count(*) FROM ingest_quarantine WHERE connector_id = %s", cid)[0][0] == len(malformed)


async def test_notables_are_read_in_pages_by_key(simulator, monkeypatch):  # noqa: F811
    """Pages by (update time, event id), never by offset: every notable is read, whatever the page size."""
    import connectors.splunk as splunk_plugin

    from app.sim import service as sim
    monkeypatch.setattr(splunk_plugin, "PAGE_SIZE", 2)
    await sim.load("mssp-multi")
    cid = q("SELECT id FROM connectors WHERE name = 'OSL-SPLUNK'")[0][0]
    out = await runner.run_fetch(cid, job_id="test", transport=simulator)
    assert out.status in ("succeeded", "partial"), out
    tl = state.running()
    open_in_source = [i for i, s in tl.incidents("osl-splunk", engine.now())
                      if s["status"] != "Closed" and not i.malformed]
    assert len(open_in_source) > 2
    assert q("SELECT count(*) FROM alarms WHERE connector_id = %s", cid)[0][0] == len(open_in_source)


async def test_queries_schema_and_updates(simulator):  # noqa: F811
    state.start("mssp-multi")
    conn = connector(simulator)
    await conn.test()
    now = engine.now()
    res = await conn.query("index=edr_logon | stats count by DeviceName", now - timedelta(days=7), now, 50)
    assert res.columns == ["DeviceName", "count"] and res.rows and res.open_url is None
    capped = await conn.query("index=edr_logon", now - timedelta(days=7), now, 3)
    assert len(capped.rows) == 3 and capped.truncated

    tables = {t.name: t for t in await conn.schema()}
    assert tables["edr_logon"].has_data and ("DeviceName", "string") in tables["edr_logon"].columns
    assert tables["network"].has_data and not tables["linux"].has_data and "_internal" not in tables

    inc = next(i for i, s in state.running().incidents("osl-splunk", now) if s["status"] != "Closed")
    eid = sim_splunk.event_id(inc)
    await conn.update_incident(eid, comment="Benign: scheduled scan.", comment_id="c-1", labels=[])
    await conn.update_incident(eid, comment="Benign: scheduled scan.", comment_id="c-1", labels=[])  # repeated
    from simulator import writes
    assert len(writes.of("osl-splunk", inc.name)["comments"]) == 1
    await conn.update_incident(eid, comment=None, comment_id="c-2", labels=["x"], close="Duplicate of #1001.")
    pages = [p async for p in conn.fetch(now - timedelta(days=3))]
    record = next(r for p in pages for r in p.records if r.get("event_id") == eid)
    alarm = conn.normalize(record)
    assert alarm.source_closed and alarm.source_status == "Closed"


async def test_query_through_the_core_with_limits(simulator):  # noqa: F811
    from app.sim import service as sim
    await sim.load("mssp-multi")
    cid = q("SELECT id FROM connectors WHERE name = 'OSL-SPLUNK'")[0][0]
    await runner.run_fetch(cid, job_id="test", transport=simulator)
    tenant_id, alarm_id = q("SELECT tenant_id, id FROM alarms WHERE connector_id = %s LIMIT 1", cid)[0]
    now = engine.now()
    async with session_scope("tenant", tenant_id) as db:
        alarm = await db.get(Alarm, alarm_id)
        actor = system_actor()
        ok = await run_query(db, actor, alarm, "index=azure_signin | head 5", now - timedelta(days=2), now,
                             transport=simulator)
        assert ok.status == "ok" and ok.tables == ["azure_signin"], ok
        sql = await run_query(db, actor, alarm, "SELECT * FROM azure_signin", now - timedelta(hours=1), now,
                              transport=simulator)
        assert sql.status == "refused" and sql.reason == "query_invalid" and "Not an SPL query" in sql.message
        held = await run_query(db, actor, alarm, "index=azure_signin", now - timedelta(days=30), now,
                               transport=simulator)
        assert held.status == "held" and held.reason == "window_too_long"
        await db.commit()
