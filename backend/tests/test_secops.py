"""Google SecOps connector, driven against its emulation in the source simulator: the service account token, cases
imported with their involved entities, the UDM search guard, queries with the organization's limits, the schema,
approved comments (once) and closing."""

import json
from datetime import timedelta

import pytest
from connectors.secops import PLUGIN, auth, udm
from simulator import engine, state, writes

from app.connectors.base import InvalidQuery
from app.connectors.http import ConnectorError, SourceHttp, new_client
from app.core.db import session_scope
from app.ingestion import runner
from app.investigation.source_query import run_query
from app.models import Alarm
from app.services.context import system_actor
from tests.test_simulator import q, simulator  # noqa: F401  (fixture)


def connector(transport, key: str = "enn-secops"):
    endpoints = {n: f"http://simulator:8090/secops/{n}" for n in PLUGIN.endpoints}
    return PLUGIN.factory({"region": "eu", "project_id": "p", "customer_id": key},
                          {"service_account_json": auth.placeholder_account()},
                          SourceHttp(client=new_client(transport)), endpoints)


def test_udm_guard_and_rows():
    assert udm.event_types('metadata.event_type = "USER_LOGIN" AND principal.ip = "10.0.0.1"') == ["USER_LOGIN"]
    assert udm.event_types('principal.hostname = "ENN-DC01"') == ["*"]  # it may return any type
    with pytest.raises(InvalidQuery, match="Not a UDM search"):
        udm.event_types("SELECT * FROM events")
    for bad in ("", "SigninLogs | take 5", "index=edr_logon | head 5", "ENN-DC01"):
        with pytest.raises(InvalidQuery):
            udm.event_types(bad)
    cols, rows = udm.rows([{"udm": {"metadata": {"eventTimestamp": "t", "eventType": "USER_LOGIN"},
                                    "principal": {"ip": ["10.0.0.1", "10.0.0.2"]}}}])
    assert cols[:2] == ["metadata.event_timestamp", "metadata.event_type"] and rows[0][2] == "10.0.0.1, 10.0.0.2"


def test_the_fields_shown_are_those_a_search_reads():
    """The API answers `emailAddresses`, a search wants `email_addresses`: shown as answered, the agent's queries were refused."""
    event = {"principal": {"user": {"emailAddresses": ["a@b.it"]}}, "target": {"file": {"sha256": "x"}},
             "additional": {"OfficeWorkload": "Exchange"}}
    assert set(udm.flatten(event)) == {"principal.user.email_addresses", "target.file.sha256", "additional.OfficeWorkload"}
    with pytest.raises(InvalidQuery, match="'target.user.email_addresses', not 'target.user.emailAddresses'"):
        udm.event_types('target.user.emailAddresses = "a@b.it"')
    assert udm.event_types('target.user.email_addresses = "commandLine.emailAddresses"') == ["*"]


def test_service_account_key_is_checked():
    with pytest.raises(ConnectorError):
        auth.service_account("not json")
    with pytest.raises(ConnectorError):
        auth.service_account(json.dumps({"type": "authorized_user"}))
    account = auth.service_account(auth.placeholder_account())
    assert auth.assertion(account, "https://oauth2.googleapis.com/token").count(".") == 2


async def test_cases_are_imported_with_entities_and_quarantine(simulator):  # noqa: F811
    from app.sim import service as sim
    await sim.load("mssp-multi")
    cid = q("SELECT id FROM connectors WHERE name = 'ENN-SECOPS'")[0][0]
    assert q("SELECT config->>'customer_id' FROM connectors WHERE id = %s", cid)[0][0] == "enn-secops"
    out = await runner.run_fetch(cid, job_id="test", transport=simulator)
    assert out.status in ("succeeded", "partial"), out
    tl = state.running()
    items = tl.incidents("enn-secops", engine.now())
    open_cases = [i for i, s in items if s["status"] != "Closed" and not i.malformed]
    assert q("SELECT count(*) FROM alarms WHERE connector_id = %s", cid)[0][0] == len(open_cases) > 0
    sev = q("SELECT DISTINCT source_severity FROM alarms WHERE connector_id = %s", cid)
    assert {s[0] for s in sev} <= {"PRIORITY_HIGH", "PRIORITY_MEDIUM", "PRIORITY_LOW", "PRIORITY_INFO"}
    assert q("SELECT count(*) FROM alarm_entities e JOIN alarms a ON a.id = e.alarm_id WHERE a.connector_id = %s",
             cid)[0][0] > 0
    malformed = [i for i, _ in items if i.malformed]
    assert q("SELECT count(*) FROM ingest_quarantine WHERE connector_id = %s", cid)[0][0] == len(malformed)


async def test_queries_schema_and_updates(simulator):  # noqa: F811
    state.start("mssp-multi")
    conn = connector(simulator)
    await conn.test()
    now = engine.now()
    res = await conn.query('metadata.event_type = "USER_LOGIN"', now - timedelta(days=7), now, 5)
    assert len(res.rows) == 5 and res.truncated and "metadata.event_type" in res.columns
    host = next(i for i, _ in state.running().incidents("enn-secops", now)).values["host"]
    hits = await conn.query(f'principal.hostname = "{host}" OR target.hostname = "{host}"',
                            now - timedelta(days=7), now, 10_000)
    assert hits.rows and not hits.truncated

    tables = {t.name: t for t in await conn.schema()}
    assert "USER_LOGIN" in tables and ("target.user.userid", "string") in tables["USER_LOGIN"].columns
    for name, _ in tables["USER_LOGIN"].columns:  # every field of the schema can be searched
        await conn.query(f'metadata.event_type = "USER_LOGIN" AND {name} != ""', now - timedelta(days=1), now, 1)

    inc = next(i for i, s in state.running().incidents("enn-secops", now) if s["status"] != "Closed")
    number = str(inc.number)
    await conn.update_incident(number, comment="Benign: maintenance window.", comment_id="c-1", labels=[])
    await conn.update_incident(number, comment="Benign: maintenance window.", comment_id="c-1", labels=[])
    assert len(writes.of("enn-secops", inc.name)["comments"]) == 1
    await conn.update_incident(number, comment=None, comment_id="c-2", labels=[], close="Approved.",
                               outcome="true_positive_malicious")
    assert writes.of("enn-secops", inc.name)["closed"]["classification"] == "MALICIOUS"
    record = next(r for p in [p async for p in conn.fetch(now - timedelta(days=3))] for r in p.records
                  if r["name"].endswith(f"/cases/{number}"))
    alarm = conn.normalize(record)
    assert alarm.source_closed and alarm.external_ref == f"#{number}"


async def test_query_through_the_core_with_limits(simulator):  # noqa: F811
    from app.sim import service as sim
    await sim.load("mssp-multi")
    cid = q("SELECT id FROM connectors WHERE name = 'ENN-SECOPS'")[0][0]
    await runner.run_fetch(cid, job_id="test", transport=simulator)
    tenant_id, alarm_id = q("SELECT tenant_id, id FROM alarms WHERE connector_id = %s LIMIT 1", cid)[0]
    now = engine.now()
    async with session_scope("tenant", tenant_id) as db:
        alarm = await db.get(Alarm, alarm_id)
        actor = system_actor()
        ok = await run_query(db, actor, alarm, 'metadata.event_type = "PROCESS_LAUNCH"', now - timedelta(days=2),
                             now, transport=simulator)
        assert ok.status == "ok" and ok.tables == ["PROCESS_LAUNCH"], ok
        sql = await run_query(db, actor, alarm, "SELECT * FROM events", now - timedelta(hours=1), now,
                              transport=simulator)
        assert sql.status == "refused" and "Not a UDM search" in sql.message
        await db.commit()
