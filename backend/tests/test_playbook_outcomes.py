"""A playbook start whose answer is lost, started twice or kept waiting, and what leaves for a service outside."""

import uuid

import httpx
import pytest

from app.connectors.contract import Action, Connector, ConnectorError, Manifest, Operation, Param, Record
from app.core.db import session_scope
from app.domain.names import is_public
from app.integrations import http as guarded
from app.integrations import instances, registry
from app.integrations.public_values import NotPublic, only_public
from app.models import Integration
from app.sync import outbox
from tests.conftest import owner_conn
from tests.test_playbooks import _setup

BODY = {"playbook_id": "isolate-host", "playbook_name": "Isolate host"}


class HttpSoar(Connector):
    """A SOAR behind the real guarded client: a container, then the start, as Splunk SOAR."""

    manifest = Manifest(name="fakesoar", label="Fake SOAR", version="1", type="soar", vendor="Test", description="t")
    config_schema = {"type": "object", "required": ["url"], "properties": {
        "url": {"type": "string", "format": "uri"}, "key": {"type": "string", "secret": True}}}
    operations = (Operation("playbooks", "Playbooks", "The playbooks.", "playbook"),)
    actions = (Action("run_playbook", "Start", "Start one.", {"playbook": Param("id", pattern=r"[a-z-]{1,40}")}),)

    def origins(self, config):
        return [config["url"]]

    def write_posts(self, config):
        return [config["url"] + "/container", config["url"] + "/start"]

    def test_connection(self, ctx):
        return self._get(ctx) and "ok"

    def run(self, ctx, operation, args):
        self._get(ctx)
        return [Record(kind="playbook", id="isolate-host", title="Isolate host")]

    def _get(self, ctx):
        r = ctx.http.request("GET", ctx.config["url"] + "/playbooks")
        if r.status != 200:
            raise ConnectorError(f"Fake SOAR answered {r.status}", public=True)
        return True

    def act(self, ctx, action, args):
        base = ctx.config["url"]
        for path in ("/container", "/start"):
            try:
                r = ctx.http.request("POST", base + path, json={})
                if r.status != 200:
                    raise ConnectorError(f"Fake SOAR answered {r.status}")
                r.json()
            except ConnectorError as e:
                e.not_started = path == "/container"
                raise
        return Record(kind="run", id="r-9", title="Started")


@pytest.fixture
def web():
    """The answers of the SOAR, by path."""
    answers: dict = {}

    def handle(request: httpx.Request) -> httpx.Response:
        a = answers.get(request.url.path, httpx.Response(200, json={}))
        if isinstance(a, Exception):
            raise a
        return httpx.Response(a.status_code, headers=a.headers, stream=httpx.ByteStream(a.content))  # read once, as on the wire

    registry.set_connectors({"fakesoar": HttpSoar()})
    guarded.set_transport(httpx.MockTransport(handle))
    guarded.set_resolver(lambda host: ["93.184.216.34"])
    yield answers
    registry.set_connectors(None)
    guarded.set_transport(None)
    guarded.set_resolver(None)


async def _start(client, w, **headers) -> httpx.Response:
    return await client.post(f"/api/v1/alarms/{w['alarm']}/playbook-runs", json={"integration_id": w["integration"], **BODY},
                             headers=headers)


async def _run(client, w) -> dict:
    return (await client.get(f"/api/v1/alarms/{w['alarm']}/playbook-runs")).json()[0]


def _journal(w) -> list[str]:
    with owner_conn() as c:
        return [r[0] for r in c.execute("SELECT details->>'event' FROM journal_entries WHERE alarm_id = %s", (w["alarm"],))]


@pytest.mark.parametrize("answer,code", [
    (httpx.ReadTimeout("slow"), "unknown_outcome"),
    (httpx.RemoteProtocolError("cut"), "unknown_outcome"),
    (httpx.Response(502), "unknown_outcome"),
    (httpx.Response(200, text="OK"), "unknown_outcome"),
    (httpx.Response(403), "playbook_failed"),          # refused: it did not start
    (httpx.Response(302), "playbook_failed"),
    (httpx.ConnectError("no"), "playbook_failed"),     # never left
    (httpx.ConnectTimeout("no"), "playbook_failed"),
])
async def test_a_start_without_a_readable_answer_is_not_called_not_started(client, web, answer, code):
    w = await _setup(client)
    web["/start"] = answer
    item = (await _start(client, w)).json()
    assert await outbox.deliver(item["id"]) == "dead"
    run = await _run(client, w)
    assert run["last_error_code"] == code
    unknown = code == "unknown_outcome"
    assert ("playbook_unknown" in _journal(w)) is unknown and ("playbook_failed" in _journal(w)) is not unknown
    assert "could not be read" not in run["last_error"]


async def test_a_failure_before_the_start_did_not_start_it(client, web):
    w = await _setup(client)
    web["/container"] = httpx.ReadTimeout("slow")
    item = (await _start(client, w)).json()
    await outbox.deliver(item["id"])
    assert (await _run(client, w))["last_error_code"] == "playbook_failed"


async def test_the_same_playbook_is_not_started_twice(client, web):
    w = await _setup(client)
    key = "k" * 32
    first = await _start(client, w, **{"Idempotency-Key": key})
    again = await _start(client, w, **{"Idempotency-Key": key})
    assert again.status_code == 201 and again.json()["id"] == first.json()["id"]  # the same request, sent again
    second = await _start(client, w)
    assert second.status_code == 409 and second.json()["error"]["code"] == "playbook_already_starting"
    assert await outbox.deliver(first.json()["id"]) == "sent"
    assert (await _start(client, w)).status_code == 201  # one that ended may be repeated


async def test_a_dead_start_is_not_sent_again_beside_another(client, web):
    w = await _setup(client)
    web["/start"] = httpx.Response(403)
    item = (await _start(client, w)).json()
    await outbox.deliver(item["id"])
    run = await _run(client, w)
    assert (await _start(client, w)).status_code == 201
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/playbook-runs/{item['id']}/resend", json={"version": run["version"]})
    assert r.status_code == 409


async def test_a_start_does_not_wait_behind_the_source(client, web, monkeypatch):
    w = await _setup(client)
    with owner_conn() as c:
        c.execute("INSERT INTO outbox (id, tenant_id, alarm_id, connector_id, kind, payload, status, attempts, next_attempt_at,"
                  " created_label, version) SELECT %s, tenant_id, id, connector_id, 'source_update', '{\"comment\": \"x\"}',"
                  " 'pending', 3, now() + interval '1 hour', 'a', 1 FROM alarms WHERE id = %s", (uuid.uuid4(), w["alarm"]))
        c.commit()
    item = (await _start(client, w)).json()
    queued = []

    async def enqueue(r, item_id):
        queued.append(str(item_id))
    monkeypatch.setattr(outbox.queue, "enqueue_sync", enqueue)
    await outbox.relay()
    assert queued == [item["id"]]


async def test_no_free_place_is_not_a_failure(client, web, monkeypatch):
    w = await _setup(client)
    item = (await _start(client, w)).json()
    monkeypatch.setattr(instances, "SLOT_WAIT", 0.01)
    taken = [instances._slots.acquire(blocking=False) for _ in range(instances.MAX_CONCURRENT)]
    try:
        assert all(taken) and await outbox.deliver(item["id"]) == "pending"
    finally:
        for _ in taken:
            instances._slots.release()
    assert _journal(w).count("playbook_failed") == 0


# --- Whether an integration answers -------------------------------------------------------------

async def _instance(w) -> Integration:
    async with session_scope("tenant", w["tid"]) as db:
        return await db.get(Integration, uuid.UUID(w["integration"]))


async def test_refused_credentials_are_seen(client, web):
    w = await _setup(client)
    web["/playbooks"] = httpx.Response(401)
    assert (await client.get(f"/api/v1/alarms/{w['alarm']}/playbooks")).json()[0]["error"]
    inst = await _instance(w)
    assert inst.last_error_code == "permission_denied" and inst.version == 1

    async def shown():
        [row] = (await client.get("/api/v1/status")).json()["integrations"]
        with owner_conn() as c:
            n = c.execute("SELECT count(*) FROM platform_events WHERE event = 'integration.failing' AND resolved_at IS NULL")
            return row["status"], row["last_error_code"], n.fetchone()[0]
    assert await shown() == ("failing", "permission_denied", 1)
    web["/playbooks"] = httpx.Response(200, json={})
    await client.get(f"/api/v1/alarms/{w['alarm']}/playbooks")
    status, _, problems = await shown()
    assert status != "failing" and problems == 0


async def test_unreadable_credentials_can_be_entered_again(client, web):
    w = await _setup(client)
    with owner_conn() as c:
        c.execute("UPDATE integrations SET secrets_enc = 'broken' WHERE id = %s", (w["integration"],))
        c.commit()
    listed = (await client.get(f"/api/v1/alarms/{w['alarm']}/playbooks")).json()
    assert "enter them again" in listed[0]["error"]
    path = f"/api/v1/organizations/{w['bo']}/integrations"
    row = (await client.get(path)).json()["integrations"][0]
    assert row["secrets_set"] == {"key": False}
    r = await client.patch(f"{path}/{w['integration']}", json={"version": row["version"], "config": {
        "url": "https://soar.example.com", "key": "new-key"}})
    assert r.status_code in (200, 204), r.text
    assert (await client.get(f"/api/v1/alarms/{w['alarm']}/playbooks")).json()[0]["error"] is None


# --- What leaves for a service outside the organization ------------------------------------------

@pytest.mark.parametrize("value,sent", [
    ("8.8.8.8", "8.8.8.8"), ("2001:4860:4860::8888", "2001:4860:4860::8888"), ("a" * 64, "a" * 64),
    ("telemetry-sync.info", "telemetry-sync.info"),
    ("https://evil.example.com/a?mail=m.rossi@acme.it#x", "https://evil.example.com/a"),
    ("http://user:pw@evil.com:8080/a", "http://evil.com:8080/a"),
    ("10.20.1.7", None), ("192.168.0.1", None), ("fd00::1", None), ("::ffff:10.0.0.1", None), ("127.0.0.1", None),
    ("dc01.corp.local", None), ("OSL-PACS01", None), ("intranet.lan", None),
    ("https://intranet.corp.local/reset?token=abc", None), ("https://10.0.0.5/x", None),
])
def test_only_public_values_leave(value, sent):
    if sent is None:
        with pytest.raises(NotPublic):
            only_public({"v": value})
    else:
        assert only_public({"v": value}) == {"v": sent}


def test_a_name_is_public_only_under_a_public_ending():
    assert is_public("example.com.") and not is_public("example") and not is_public("com")


async def test_the_core_refuses_whatever_the_plugin_accepts(client, web, monkeypatch):
    w = await _setup(client)

    class Outside(HttpSoar):
        manifest = Manifest(name="fakesoar", label="Reputation", version="1", type="threat_intel", vendor="T",
                            description="t", external=True)
        operations = (Operation("ip", "IP", "An IP.", "indicator", {"ip": Param("ip")}),)
        asked: list = []

        def run(self, ctx, operation, args):
            Outside.asked.append(args)
            return []
    inst = await _instance(w)
    async with session_scope("tenant", w["tid"]) as db:
        with pytest.raises(instances.IntegrationFailed) as e:
            await instances.run(db, inst, Outside(), "ip", {"ip": "10.20.1.7"})
        await instances.run(db, inst, Outside(), "ip", {"ip": "8.8.8.8"})
    assert e.value.code == "internal_value" and Outside.asked == [{"ip": "8.8.8.8"}]


@pytest.mark.parametrize("path,answer,after", [
    ("/start", httpx.Response(200, json={}), False),   # it left, then the follow-up failed: it may have started
    ("/start", httpx.Response(403), True)])
def test_a_later_read_does_not_change_what_a_write_did(web, path, answer, after):
    web[path], web["/state"] = answer, httpx.Response(403)
    http = guarded.SafeHttp("X", ["https://soar.example.com"], [], write_posts=["https://soar.example.com/start"])
    http.request("POST", "https://soar.example.com/start", json={})
    http.request("GET", "https://soar.example.com/state")
    assert http.unsure is not after


def test_a_shortened_url_is_said():
    class Outside(HttpSoar):
        manifest = Manifest(name="x", label="Reputation", version="1", type="threat_intel", vendor="T", description="t",
                            external=True)
        operations = (Operation("url", "URL", "A URL.", "indicator", {"url": Param("url")}),)
    said = instances.notice(Outside(), "url", {"url": "https://docs.example.com/uc?id=EVIL"})
    assert "about https://docs.example.com/uc, not about the whole address" in said
    assert instances.notice(Outside(), "url", {"url": "https://docs.example.com/uc"}) == ""
