"""SOAR playbooks (Nexum): the analyst lists the organization's playbooks, approves a start; the outbox starts it
once through the plugin's action, with its journal and audit; a failure is a dead letter, never repeated on its
own, and can be sent again."""

import pytest

from app.connectors.contract import Action, Connector, Context, Manifest, Operation, Param, Record
from app.integrations import registry
from app.sync import outbox
from tests.conftest import owner_conn, sign_in
from tests.test_ai import world


class FakeSoar(Connector):
    manifest = Manifest(name="fakesoar", label="Fake SOAR", version="1", type="soar", vendor="Test", description="t")
    config_schema = {"type": "object", "required": ["url"], "properties": {"url": {"type": "string", "format": "uri"}}}
    operations = (Operation("playbooks", "Playbooks", "The playbooks.", "playbook"),)
    actions = (Action("run_playbook", "Start", "Start one.", {"playbook": Param("id", pattern=r"[a-z-]{1,40}")}),)
    started: list = []
    fail = False

    def origins(self, config):
        return [config["url"]]

    def test_connection(self, ctx: Context) -> str:
        return "ok"

    def run(self, ctx, operation, args):
        return [Record(kind="playbook", id="block-user", title="Block user")]

    def act(self, ctx, action, args):
        if FakeSoar.fail:
            from app.connectors.contract import ConnectorError
            raise ConnectorError("Fake SOAR: refused", retryable=False, public=True)
        FakeSoar.started.append(args)
        return Record(kind="run", id="r-1", title="Started", url="https://soar.example.com/runs/r-1",
                      fields={"State": "Started"})


@pytest.fixture
def soar():
    registry.set_connectors({"fakesoar": FakeSoar()})
    FakeSoar.started, FakeSoar.fail = [], False
    yield
    registry.set_connectors(None)


async def _setup(client) -> dict:
    w = world()
    await sign_in(client, "root@nexum.test")
    p = (await client.get("/api/v1/platform/integrations")).json()
    await client.put("/api/v1/platform/integrations", json={"version": p["version"], "enabled": ["fakesoar"],
                                                             "allow_private": False})
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin@acme.test")
    r = await client.post(f"/api/v1/organizations/{w['bo']}/integrations",
                          json={"plugin": "fakesoar", "name": "SOAR", "config": {"url": "https://soar.example.com"}})
    assert r.status_code == 201, r.text
    w["integration"] = r.json()["id"]
    return w


async def test_list_approve_and_start(client, soar):
    w = await _setup(client)
    listed = (await client.get(f"/api/v1/alarms/{w['alarm']}/playbooks")).json()
    assert listed[0]["product"] == "Fake SOAR" and listed[0]["playbooks"][0]["id"] == "block-user"
    bad = await client.post(f"/api/v1/alarms/{w['alarm']}/playbook-runs",
                            json={"integration_id": w["integration"], "playbook_id": "Block User!"})
    assert bad.status_code == 422 or bad.status_code == 400
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/playbook-runs",
                          json={"integration_id": w["integration"], "playbook_id": "block-user", "playbook_name": "Block user"})
    assert r.status_code == 201, r.text
    item = r.json()
    assert item["status"] == "pending" and FakeSoar.started == []

    assert await outbox.deliver(item["id"]) == "sent"
    [args] = FakeSoar.started
    assert args["playbook"] == "block-user" and "a.ferri@bancaorizzonte.it" in args["entities"]
    assert args["alarm_url"].endswith(f"/alarms/{w['alarm']}")
    runs = (await client.get(f"/api/v1/alarms/{w['alarm']}/playbook-runs")).json()
    assert runs[0]["status"] == "sent" and runs[0]["run_url"] == "https://soar.example.com/runs/r-1"
    with owner_conn() as c:
        events = [r[0] for r in c.execute("SELECT action FROM audit_log WHERE target_id = %s ORDER BY id", (str(w["alarm"]),))]
        journal = [r[0] for r in c.execute("SELECT details->>'event' FROM journal_entries WHERE alarm_id = %s", (w["alarm"],))]
    assert "playbook.run.requested" in events and "playbook.run.started" in events
    assert "playbook_started" in journal


async def test_failure_is_dead_and_can_be_sent_again(client, soar):
    w = await _setup(client)
    item = (await client.post(f"/api/v1/alarms/{w['alarm']}/playbook-runs",
                              json={"integration_id": w["integration"], "playbook_id": "block-user"})).json()
    FakeSoar.fail = True
    assert await outbox.deliver(item["id"]) == "dead"
    run = (await client.get(f"/api/v1/alarms/{w['alarm']}/playbook-runs")).json()[0]
    assert run["status"] == "dead" and "refused" in run["last_error"]
    assert await outbox.deliver(item["id"]) == "skipped"  # never repeated on its own
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/playbook-runs/{item['id']}/resend", json={"version": run["version"]})
    assert r.status_code == 204
    FakeSoar.fail = False
    assert await outbox.deliver(item["id"]) == "sent"


async def test_viewer_cannot_start(client, soar):
    w = await _setup(client)
    from tests.conftest import make_user
    make_user("viewer@acme.test", "viewer", w["tid"])
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "viewer@acme.test")
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/playbook-runs",
                          json={"integration_id": w["integration"], "playbook_id": "block-user"})
    assert r.status_code == 403


async def test_turned_off_by_the_organization_setting(client, soar):
    w = await _setup(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {"playbooks": {"enabled": False}}})
    assert r.status_code == 200, r.text
    assert (await client.get(f"/api/v1/alarms/{w['alarm']}/playbooks")).json() == []
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/playbook-runs",
                          json={"integration_id": w["integration"], "playbook_id": "block-user"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "playbooks_disabled"


async def test_every_playbook_can_be_chosen(client, soar, monkeypatch):
    """The cap of ten records is for what a model reads: an organization with more playbooks saw the first ten only."""
    w = await _setup(client)
    monkeypatch.setattr(FakeSoar, "run", lambda self, ctx, op, args: [
        Record(kind="playbook", id=f"p{i}", title=f"Play\x00book {i}") for i in range(130)])
    listed = (await client.get(f"/api/v1/alarms/{w['alarm']}/playbooks")).json()[0]["playbooks"]
    assert len(listed) == 100 and listed[0]["name"] == "Play\ufffdbook 0"
