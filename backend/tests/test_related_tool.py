"""The agent's correlation (`related_alarms`): an account or a host is found by its short name or in full."""

import uuid

from app.ai.engine import Runner
from app.core.db import session_scope
from app.models import Alarm
from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, owner_conn


def _alarm(tid, org, k, title: str, *entities: tuple[str, str]) -> uuid.UUID:
    aid = make_alarm(tid, org, k, title)
    with owner_conn() as c:
        for type_, value in entities:
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)",
                      (tid, aid, type_, value))
    return aid


async def test_the_correlation_finds_an_account_or_a_host_in_any_of_its_forms(client):
    tid = make_tenant("Acme")
    org, other = make_organization(tid, "Hospital"), make_organization(tid, "Bank")
    k, k2 = make_connector(tid, org, "H"), make_connector(tid, other, "B")
    this = _alarm(tid, org, k, "this", ("account", "p.bianchi@acme.it"), ("host", "WS-12"))
    _alarm(tid, org, k, "in full", ("account", "P.Bianchi@acme.it"), ("host", "ws-12.corp.local"))
    _alarm(tid, org, k, "domain form", ("account", "ACME\\p.bianchi"))
    _alarm(tid, org, k, "someone else", ("account", "bianchi@acme.it"), ("host", "WS-120.corp.local"), ("ip", "10.20.1.12"))
    _alarm(tid, other, k2, "another organization", ("account", "p.bianchi@acme.it"), ("host", "WS-12"))
    async with session_scope("tenant", tid) as db:
        alarm = await db.get(Alarm, this)
    runner = Runner.__new__(Runner)
    runner.related_days = 30

    async def found(value: str) -> list[str]:
        return sorted(a["title"] for a in await Runner.related(runner, alarm, value))

    for value in ("p.bianchi", "p.bianchi@acme.it", "ACME\\p.bianchi", " P.BIANCHI "):
        assert await found(value) == ["domain form", "in full"], value
    for value in ("WS-12", "ws-12.corp.local"):
        assert await found(value) == ["in full"], value
    assert await found("10.20.1.12") == ["someone else"]
    assert await found("10.20.1.1") == await found("bianch") == await found("") == []
    match = (await Runner.related(runner, alarm, "ws-12"))[0]
    assert match["matched_as"] == "host" and match["matched_value"] == "ws-12.corp.local" and match["id"]
