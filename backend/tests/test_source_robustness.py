"""What a source may answer in practice: records of an odd shape, characters the database cannot keep, a write whose
answer is lost. None of them stops the import, and a comment is written once."""

import json
import random

import httpx
import pytest
from connectors.secops import PLUGIN as SECOPS
from connectors.secops import cases
from connectors.sentinel import PLUGIN as SENTINEL
from connectors.splunk import PLUGIN as SPLUNK
from connectors.splunk import notables

from app.connectors.base import InvalidRecord
from app.connectors.http import ConnectorError, SourceHttp, new_client
from app.ingestion import runner
from tests.conftest import make_connector, make_organization, make_tenant, owner_conn
from tests.sentinel_fake import ENTITIES, FakeAzure, incident


def q(sql, *args):
    with owner_conn() as c:
        return c.execute(sql, args).fetchall()


async def no_sleep(_s):
    return None


@pytest.mark.parametrize("field,value,quarantined", [
    ("title", 5, True), ("additionalData", ["x"], True), ("createdTimeUtc", 5, True), ("lastModifiedTimeUtc", 5, True),
    (None, "text", True), ("name", "n" * 300, True),
    ("title", "cmd\x00.exe", False), ("description", "half \ud800 pair", False), ("other", "\x00", False)])
async def test_one_odd_record_never_stops_the_import(field, value, quarantined):
    tid = make_tenant("SOC")
    cid = make_connector(tid, make_organization(tid, "Banca"))
    odd, good = incident("odd", 1, modified_ago=20), incident("good", 2, modified_ago=10, title="Another rule")
    if field is None:
        odd["properties"] = value
    elif field == "name":
        odd["name"] = value
    else:
        odd["properties"][field] = value
    fake = FakeAzure([])

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/incidents"):
            return httpx.Response(200, content=json.dumps({"value": [odd, good]}))
        return fake.handler(request)

    out = await runner.run_fetch(cid, job_id="t", transport=httpx.MockTransport(answer))
    assert out.status == ("partial" if quarantined else "succeeded"), out
    assert q("SELECT count(*) FROM alarms WHERE external_id = 'good'")[0][0] == 1
    assert q("SELECT count(*) FROM ingest_quarantine")[0][0] == (1 if quarantined else 0)


def test_times_no_calendar_has_are_an_invalid_record():
    for read, value in ((notables.ts, "1e300"), (notables.ts, "inf"), (cases.ms, "9" * 30)):
        with pytest.raises(InvalidRecord):
            read(value)


class Lossy:
    """Takes each write, then loses the answer to the first one."""

    def __init__(self):
        self.comments: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body, path = request.content.decode(), request.url.path
        if path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t"})
        if path.endswith("/notable_update") or (path.endswith("/caseComments") and request.method == "POST"):
            self.comments.append(body)
            if len(self.comments) == 1:
                raise httpx.ReadTimeout("lost", request=request)
            return httpx.Response(200, json={"success": True})
        if path.endswith("/search/jobs"):
            return httpx.Response(200, json={"results": [{"count": str(len(self.comments))}]})
        return httpx.Response(200, json={"caseComments": [{"comment": "Benign. [nexum:c-1]"} for _ in self.comments]})


@pytest.mark.parametrize("plugin,config,secrets", [
    (SPLUNK, {"base_url": "https://splunk.example.com:8089"}, {"token": "t"}),
    (SECOPS, {"project_id": "p", "customer_id": "c", "region": "eu"}, None)])
async def test_a_comment_whose_answer_is_lost_is_written_once(plugin, config, secrets):
    source = Lossy()
    http = SourceHttp(client=new_client(httpx.MockTransport(source.handler)), sleep=no_sleep)
    conn = plugin.factory(config, secrets or plugin.simulator_placeholders(), http,
                          None if secrets else {"oauth": "http://sim/token", "api": "http://sim"})
    with pytest.raises(ConnectorError) as lost:
        await conn.update_incident("7", comment="Benign.", comment_id="c-1", labels=[])
    assert lost.value.retryable  # the outbox sends it again, and finds the comment
    await conn.update_incident("7", comment="Benign.", comment_id="c-1", labels=[])
    assert len(source.comments) == 1


@pytest.mark.parametrize("text,sent", [
    ("SigninLogs | take 5;", "SigninLogs | take 5"),
    ("SigninLogs | where a == ';' ; // done; bye", "SigninLogs | where a == ';'"),
    ("SigninLogs | summarize n=count() by b | render timechart", "SigninLogs | summarize n=count() by b"),
    ("SigninLogs | where a == '| render x'", "SigninLogs | where a == '| render x'"),
    ("SigninLogs // a | render b", "SigninLogs // a | render b")])
async def test_a_query_is_sent_so_that_its_rows_can_be_limited(text, sent):
    from datetime import UTC, datetime
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        seen.append(json.loads(request.content)["query"])
        return httpx.Response(200, json={"tables": [{"columns": [{"name": "a"}], "rows": [["x\x00"]]}]})

    config = {"tenant_id": "t", "client_id": "c", "subscription_id": "s", "resource_group": "r", "workspace_name": "w",
              "workspace_id": "id"}
    conn = SENTINEL.factory(config, {"client_secret": "s"}, SourceHttp(client=new_client(httpx.MockTransport(answer))))
    now = datetime.now(UTC)
    result = await conn.query(text, now, now, 5)
    assert seen == [f"{sent}\n| take 6"]
    assert result.rows == [["x\ufffd"]]  # the database keeps no null character


AZURE = {"tenant_id": "t", "client_id": "c", "subscription_id": "s", "resource_group": "r", "workspace_name": "w",
         "workspace_id": "id"}


async def test_rows_the_service_stopped_reading_are_not_all_of_them():
    from datetime import UTC, datetime

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": None})
        return httpx.Response(200, json={"tables": [{"columns": [{"name": "a"}], "rows": [[1]]}],
                                         "error": {"code": "PartialError", "message": "limits"}})

    conn = SENTINEL.factory(AZURE, {"client_secret": "s"}, SourceHttp(client=new_client(httpx.MockTransport(answer))))
    now = datetime.now(UTC)
    assert (await conn.query("SigninLogs", now, now, 5)).truncated


async def test_a_splunk_search_that_failed_is_not_an_empty_answer():
    from datetime import UTC, datetime
    conn = SPLUNK.factory({"base_url": "https://splunk.example.com:8089"}, {"token": "t"}, SourceHttp(client=new_client(
        httpx.MockTransport(lambda r: httpx.Response(200, json={
            "results": [], "messages": [{"type": "FATAL", "text": "Search auto-canceled"}]})))))
    now = datetime.now(UTC)
    with pytest.raises(ConnectorError, match="auto-canceled"):
        await conn.query("index=main", now, now, 5)


async def test_a_credential_no_header_can_hold_and_an_odd_schema_are_reported(client):
    from app.investigation import schema
    from tests.conftest import make_user, sign_in
    tid = make_tenant("SOC")
    org = make_organization(tid, "Banca")
    make_user("admin@soc.test", "tenant_admin", tid)
    await sign_in(client, "admin@soc.test")
    r = await client.post("/api/v1/connectors", json={
        "type": "splunk", "organization_id": str(org), "name": "SPL",
        "settings": {"base_url": "https://splunk.example.com:8089", "token": "abc…"}})
    assert r.status_code == 201, r.text
    run = await client.post(f"/api/v1/connectors/{r.json()['id']}/test")
    assert run.status_code == 200 and run.json()["error_code"] == "configuration", run.text

    odd = httpx.MockTransport(lambda r: httpx.Response(200, json={"access_token": "t", "tables": [{"name": "T", "columns": 5}]}))
    cid = make_connector(tid, org, name="SEN")
    with owner_conn() as c:
        c.execute("UPDATE connectors SET config = %s WHERE id = %s", (json.dumps(AZURE), cid))
    assert await schema.refresh(cid, transport=odd) == "failed"
    assert q("SELECT error_code FROM source_schemas WHERE connector_id = %s", cid)[0][0] == "invalid_response"


@pytest.mark.parametrize("plugin,field", [(SPLUNK, "web_url"), (SECOPS, "console_url")])
def test_the_address_of_a_console_is_an_address(plugin, field):
    """It becomes the link *Open in source* of every alarm."""
    from app.core.errors import Invalid
    from app.services.connectors import validate_settings
    values = {f.name: "a" for f in plugin.fields if f.required} | {"region": "eu"} if plugin is SECOPS else {
        "base_url": "https://s.example.com:8089", "token": "t"}
    config, _ = validate_settings(plugin, {**values, field: "https://console.example.com/x"}, creating=True, secrets_set=set())
    assert config[field] == "https://console.example.com/x"
    for wrong in ("javascript:alert(1)", "splunk.example.com"):
        with pytest.raises(Invalid):
            validate_settings(plugin, {**values, field: wrong}, creating=True, secrets_set=set())


async def test_an_entity_too_long_for_the_index_does_not_stop_the_import():
    """A value of 1000 characters of three bytes each: PostgreSQL indexes at most 2704 bytes, and the page failed at every
    run."""
    tid = make_tenant("SOC")
    cid = make_connector(tid, make_organization(tid, "Banca"))
    fake = FakeAzure([incident("a1", 1), incident("a2", 2)])
    letters = random.Random(1)  # noqa: S311
    name = "".join(chr(letters.randint(0x4E00, 0x9FFF)) for _ in range(1000))
    fake.entities = [{"kind": "Url", "properties": {"url": name}}, *ENTITIES]
    out = await runner.run_fetch(cid, transport=fake.transport())
    assert (out.status, out.result.created) == ("succeeded", 2)
    [(value,)] = q("SELECT DISTINCT value FROM alarm_entities WHERE length(value) > 500")
    assert name.startswith(value)


async def test_a_change_dated_in_the_future_does_not_hide_the_next_ones():
    """A wrong clock at the source: the cursor followed it, and nothing was imported until that date."""
    tid = make_tenant("SOC")
    cid = make_connector(tid, make_organization(tid, "Banca"))
    fake = FakeAzure([incident("ahead", 1, modified_ago=-60 * 24 * 365)])
    assert (await runner.run_fetch(cid, transport=fake.transport())).result.created == 1
    fake.incidents.append(incident("next", 2, modified_ago=0))
    assert (await runner.run_fetch(cid, transport=fake.transport())).result.created == 1
    # One that went ahead before this fix comes back.
    with owner_conn() as c:
        c.execute("UPDATE connector_state SET cursor = '2099-01-01T00:00:00.000000Z'")
    fake.incidents.append(incident("last", 3, modified_ago=0))
    assert (await runner.run_fetch(cid, transport=fake.transport())).result.created == 1
    assert q("SELECT cursor FROM connector_state")[0][0] < "2099"
