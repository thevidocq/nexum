"""Sentinel connector contract: token, pagination, entities, normalisation, retries, errors."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from connectors.sentinel import PLUGIN, entity_of

from app.connectors.base import InvalidRecord
from app.connectors.http import ConnectorError, SourceHttp, new_client
from tests.sentinel_fake import FakeAzure, incident

CONFIG = {"cloud": "public", "tenant_id": "tid", "client_id": "cid", "subscription_id": "sub", "resource_group": "rg",
          "workspace_name": "ws"}


async def no_sleep(_s: float) -> None:
    return None


def make(fake: FakeAzure, **http_kw):
    http = SourceHttp(client=new_client(fake.transport()), sleep=no_sleep, **http_kw)
    return PLUGIN.factory(CONFIG, {"client_secret": "x"}, http), http


async def collect(conn, since):
    pages = []
    async for p in conn.fetch(since):
        pages.append(p)
    return pages


async def test_fetch_pages_enrich_and_normalize():
    fake = FakeAzure([incident("a1", 1, modified_ago=30), incident("a2", 2, modified_ago=20),
                      incident("a3", 3, modified_ago=10, severity="Informational", status="Closed")])
    conn, http = make(fake)
    pages = await collect(conn, datetime.now(UTC) - timedelta(hours=1))
    assert [len(p.records) for p in pages] == [2, 1]
    assert pages[0].cursor < pages[1].cursor  # cursor advances with the newest change seen
    rec = await conn.enrich(pages[0].records[0])
    alarm = conn.normalize(rec)
    assert alarm.external_id == "a1" and alarm.external_ref == "#1" and alarm.source_severity == "High"
    assert alarm.mitre_tactics == ["InitialAccess"] and alarm.products == ["Azure AD Identity Protection"]
    assert {(e.type, e.value) for e in alarm.entities} == {
        ("account", "admin@bancaorizzonte.it"), ("ip", "102.89.0.1"), ("host", "dc01.corp.local"),
        ("file_hash", "abc123")}
    assert alarm.raw["entities"] and "_entities" not in alarm.raw
    closed = conn.normalize(await conn.enrich(pages[1].records[0]))
    assert closed.source_closed is True
    assert fake.calls.count("POST /tid/oauth2/v2.0/token") == 1  # token cached


async def test_filter_since_is_honoured():
    fake = FakeAzure([incident("old", 1, modified_ago=600), incident("new", 2, modified_ago=5)])
    conn, _ = make(fake)
    pages = await collect(conn, datetime.now(UTC) - timedelta(minutes=30))
    assert [r["name"] for p in pages for r in p.records] == ["new"]


async def test_rate_limit_is_retried_after_retry_after():
    fake = FakeAzure([incident("a1", 1)])
    fake.fail_list_with = [httpx.Response(429, headers={"Retry-After": "7"}, json={"error": {"code": "TooManyRequests"}})]
    waits: list[float] = []

    async def record_sleep(s: float) -> None:
        waits.append(s)

    http = SourceHttp(client=new_client(fake.transport()), sleep=record_sleep)
    conn = PLUGIN.factory(CONFIG, {"client_secret": "x"}, http)
    pages = await collect(conn, datetime.now(UTC) - timedelta(hours=1))
    assert len(pages[0].records) == 1
    assert waits == [7.0] and http.stats.rate_limited == 1 and http.stats.retries == 1


async def test_server_errors_retry_then_give_up():
    fake = FakeAzure([incident("a1", 1)])
    fake.fail_list_with = [httpx.Response(503) for _ in range(10)]
    reports = []

    async def on_error(r):
        reports.append(r)

    conn, http = make(fake, on_error=on_error, max_attempts=3)
    with pytest.raises(ConnectorError) as exc:
        await collect(conn, datetime.now(UTC))
    assert exc.value.code == "server_error"
    assert [r.will_retry for r in reports] == [True, True, False]


async def test_auth_failure_is_not_retried():
    fake = FakeAzure([])
    fake.token_status = 401
    conn, http = make(fake)
    with pytest.raises(ConnectorError) as exc:
        await conn.test()
    assert exc.value.code == "auth_failed" and http.stats.calls == 1


async def test_permission_denied_and_not_found():
    for status, code in ((403, "permission_denied"), (404, "not_found")):
        fake = FakeAzure([])
        fake.fail_list_with = [httpx.Response(status, json={"error": {"code": "AuthorizationFailed"}})]
        conn, _ = make(fake)
        with pytest.raises(ConnectorError) as exc:
            await conn.test()
        assert exc.value.code == code and exc.value.vendor_code == "AuthorizationFailed"


async def test_malformed_records_are_invalid():
    conn, _ = make(FakeAzure([]))
    bad_severity = incident("x", 1, severity="Critical")
    with pytest.raises(InvalidRecord):
        conn.normalize(bad_severity)
    no_ts = incident("y", 2)
    del no_ts["properties"]["lastModifiedTimeUtc"]
    with pytest.raises(InvalidRecord):
        conn.normalize(no_ts)
    with pytest.raises(InvalidRecord):
        conn.identify({"properties": {}})


async def test_next_link_to_another_host_is_refused():
    fake = FakeAzure([incident("a1", 1), incident("a2", 2)], page_size=1)
    orig = fake.handler

    def handler(req):
        resp = orig(req)
        if req.url.path.endswith("/incidents"):
            body = resp.json()
            if "nextLink" in body:
                body["nextLink"] = "https://evil.example.com/steal"
            return httpx.Response(200, json=body)
        return resp

    http = SourceHttp(client=new_client(httpx.MockTransport(handler)), sleep=no_sleep)
    conn = PLUGIN.factory(CONFIG, {"client_secret": "x"}, http)
    with pytest.raises(ConnectorError) as exc:
        await collect(conn, datetime.now(UTC) - timedelta(hours=1))
    assert exc.value.code == "invalid_response"


def test_entity_mapping_fallbacks():
    assert entity_of({"kind": "Account", "properties": {"accountName": "bob", "ntDomain": "CORP"}}).value == "CORP\\bob"
    assert entity_of({"kind": "Url", "properties": {"url": "https://x.test/a"}}).type == "url"
    assert entity_of({"kind": "Mailbox", "properties": {"friendlyName": "m@x"}}).type == "mailbox"
    assert entity_of({"kind": "Ip", "properties": {}}) is None
