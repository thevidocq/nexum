"""No alarm is lost when the source changes while its pages are read, for every connector: an incident changed
meanwhile moves in the order of its source, and the one at the edge of a page must still be read."""

import asyncio
import importlib
from datetime import timedelta

import httpx
import pytest
from simulator import engine, state

from tests.sentinel_fake import FakeAzure, incident
from tests.test_secops import connector as secops
from tests.test_sentinel import collect, make
from tests.test_simulator import simulator  # noqa: F401  (fixture)
from tests.test_splunk import connector as splunk


def sentinel(transport, key="osl-sentinel"):
    from connectors.sentinel import PLUGIN

    from app.connectors.http import SourceHttp, new_client
    endpoints = {n: f"http://simulator:8090/sentinel/{n}" for n in PLUGIN.endpoints}
    config = {"cloud": "public", "tenant_id": "simulator", "client_id": "simulator", "subscription_id": "s",
              "resource_group": "r", "workspace_name": key}
    return PLUGIN.factory(config, {"client_secret": "x"}, SourceHttp(client=new_client(transport)), endpoints)


SOURCES = {"sentinel": (sentinel, "osl-sentinel", "mssp-demo"), "splunk": (splunk, "osl-splunk", "mssp-multi"),
           "secops": (secops, "enn-secops", "mssp-multi")}


@pytest.mark.parametrize("name", SOURCES)
async def test_nothing_is_skipped_when_incidents_change_between_the_pages(simulator, monkeypatch, name):  # noqa: F811
    build, key, scenario = SOURCES[name]
    monkeypatch.setattr(importlib.import_module(f"connectors.{name}"), "PAGE_SIZE", 5)
    timeline = state.start(scenario)
    start = engine.now()
    there = [i for i, _ in timeline.incidents(key, start)]
    assert len(there) > 20
    conn = build(simulator, key)
    read, pages, last = set(), 0, None
    async for page in conn.fetch(start - timedelta(days=20)):
        pages += 1
        assert last is None or page.cursor is None or page.cursor >= last
        last = page.cursor or last
        for r in page.records:
            read.add(conn.identify(r).external_id)
        # After each page one of the oldest incidents changes: it leaves its place, and those after it move up.
        old = min(there, key=lambda i: i.state_at(engine.now())["modified"])
        old.changes.append((engine.now(), {"status": "Active"}))
        assert pages < 200
    assert pages > 3 and len(read) == len(there)


async def test_the_cursor_of_secops_never_passes_the_start_of_the_reading(simulator, monkeypatch):  # noqa: F811
    """Its list is read whole, newest created first: a case changed on a page already gone by, before one changed on
    a later page, would stay behind the cursor."""
    monkeypatch.setattr("connectors.secops.PAGE_SIZE", 5)
    timeline = state.start("mssp-multi")
    last_listed = min((i for i, _ in timeline.incidents("enn-secops", engine.now())), key=lambda i: i.created)
    read_from: list = []

    async def answer(request: httpx.Request) -> httpx.Response:
        async with httpx.AsyncClient(transport=simulator) as c:
            r = await c.send(httpx.Request(request.method, request.url, headers=request.headers, content=request.content))
        if request.url.path.endswith("/cases") and not read_from:
            read_from.append(engine.now())
            await asyncio.sleep(0.05)  # its times are in milliseconds
            last_listed.changes.append((engine.now(), {"status": "Active"}))
        return httpx.Response(r.status_code, content=r.content, headers={"content-type": "application/json"})

    pages = await collect(secops(httpx.MockTransport(answer)), engine.now() - timedelta(days=20))
    assert any(r["name"].endswith(f"/cases/{last_listed.number}") for r in pages[-1].records)
    assert pages[-1].cursor <= read_from[0].strftime("%Y-%m-%dT%H:%M:%S.%fZ")


async def test_incidents_of_one_instant_are_read_across_the_pages():
    """A bulk change gives many incidents the same time: more than a page of them is still read whole, once."""
    same = [incident(f"s{n}", n, modified_ago=20) for n in range(1, 8)]
    for i in same:
        i["properties"]["lastModifiedTimeUtc"] = same[0]["properties"]["lastModifiedTimeUtc"]
    items = [incident("a1", 11, modified_ago=30), *same, incident("z1", 12, modified_ago=10)]
    conn, _ = make(FakeAzure(items, page_size=2))
    pages = await collect(conn, engine.now() - timedelta(hours=1))
    names = [r["name"] for p in pages for r in p.records]
    assert set(names) == {i["name"] for i in items}
