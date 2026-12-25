"""What a request can hold: values the database cannot store and tampered page cursors. Each is refused
with its reason, never a server error."""

import base64
import json
import uuid

from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, sign_in


async def _admin(client) -> dict:
    tid = make_tenant("Acme")
    org = make_organization(tid, "Alpha")
    make_user("admin@acme.test", "tenant_admin", tid, mfa_required=False)
    await sign_in(client, "admin@acme.test")
    k = make_connector(tid, org)
    return {"org": org, "alarms": [make_alarm(tid, org, k, f"Alarm {n}") for n in range(3)]}


async def test_a_value_the_database_cannot_hold_is_refused(client):
    w = await _admin(client)
    note = f"/api/v1/alarms/{w['alarms'][0]}/journal"
    for r in (await client.post(note, json={"type": "note", "body": "pasted\x00log"}),
              await client.get("/api/v1/alarms", params={"q": "a\x00"}),
              await client.patch("/api/v1/settings", json={"version": 2**40, "default_language": "en"}),
              await client.post("/api/v1/account/pools", content=json.dumps(
                  {"name": "\ud800", "organization_ids": [str(w["org"])]}), headers={"content-type": "application/json"}),
              await client.patch("/api/v1/ai/settings", json={"version": 0, "sections": {
                  "investigation": {"instructions": "a\x00"}}})):
        assert (r.status_code, r.json()["error"]["code"]) == (422, "invalid_value"), r.text
    assert (await client.get(note)).json() == []


async def test_a_tampered_cursor_is_refused(client):
    await _admin(client)

    def cursor(value) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    now, some = "2026-12-24T10:00:00+00:00", str(uuid.uuid4())
    page = (await client.get("/api/v1/alarms", params={"limit": 1})).json()
    assert (await client.get("/api/v1/alarms", params={"limit": 1, "cursor": page["next_cursor"]})).status_code == 200
    for bad in (5, None, {}, [], [True, now, some], [3, now, 7], [3, [], some], [1.5, now, some], ["3", now, some]):
        r = await client.get("/api/v1/alarms", params={"cursor": cursor(bad)})
        assert (r.status_code, r.json()["error"]["code"]) == (422, "invalid_cursor"), bad
    deep = base64.urlsafe_b64encode(b"[" * 1400).decode().rstrip("=")
    assert (await client.get("/api/v1/alarms", params={"cursor": deep})).status_code == 422


async def test_a_provider_that_is_not_an_id_is_refused(client):
    w = await _admin(client)
    body = {"version": 0, "sections": {"provider": {"provider_id": "gpt"}}}
    for path in ("/api/v1/ai/settings", f"/api/v1/organizations/{w['org']}/ai"):
        r = await client.patch(path, json=body)
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "provider_id"
    make_user("root@nexum.test", "super_admin", mfa_required=False)
    await sign_in(client, "root@nexum.test")
    assert (await client.patch("/api/v1/platform/ai", json=body)).status_code == 422


async def test_a_source_setting_that_cannot_be_encoded_is_refused_not_an_error(client):
    """The fingerprint of the request, taken for its Idempotency-Key, failed on half a surrogate pair: a server error."""
    tid = make_tenant("T")
    org = make_organization(tid, "Org")
    make_user("admin@t.test", "tenant_admin", tid)
    await sign_in(client, "admin@t.test")
    r = await client.post("/api/v1/connectors", content=json.dumps({
        "type": "sentinel", "organization_id": str(org), "name": "S", "settings": {"region": "\ud800"}}),
        headers={"content-type": "application/json"})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "unknown_setting")
