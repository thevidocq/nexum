"""Regressions from the second review round: a refused AI run never counts against the hourly limit, a malformed
verdict list never crashes, account protections (own reset, change-password lockout, locked answer, invited user),
release of a closed alarm, outbox resend by kind, connector values that become part of a host, the verdict-check
provider, and the journal's order."""

import uuid

import pytest
from connectors.secops import PLUGIN as SECOPS

from app.core.db import session_scope
from app.core.errors import Invalid
from app.investigation.agent import _items
from app.services.connectors import validate_settings
from tests.conftest import PASSWORD, make_tenant, make_user, owner_conn, sign_in
from tests.test_ai import world

H = {"X-Requested-With": "nexum"}


def test_a_malformed_list_field_never_crashes_the_verdict():
    assert _items([1, 2]) == [1, 2]
    assert _items(3) == [] and _items({"a": 1}) == [] and _items(None) == [] and _items("x") == []


def test_a_value_that_becomes_part_of_a_host_must_match_its_pattern():
    base = {"project_id": "p", "customer_id": "c", "service_account_json": "{}"}
    validate_settings(SECOPS, {**base, "region": "europe-west2"}, creating=True, secrets_set=set())
    with pytest.raises(Invalid) as e:
        validate_settings(SECOPS, {**base, "region": "evil.example/x?"}, creating=True, secrets_set=set())
    assert e.value.details["field"] == "region"


async def test_refused_runs_never_count_against_the_hourly_limit(client):
    from app.ai.engine import NOT_COUNTED
    w = world()
    with owner_conn() as c:
        for code in ("ai_limit_hourly",) * 5:
            rid = uuid.uuid4()
            c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, mode, trigger, status, kind, "
                      "investigation_id, requested_label, input_tokens, output_tokens, started_at, error_code) "
                      "VALUES (%s,%s,%s,%s,'llm','automatic','failed','investigation',%s,'x',0,0,now(),%s)",
                      (rid, w["tid"], w["bo"], w["alarm"], rid, code))
        [(counted,)] = c.execute(
            "SELECT count(*) FROM ai_runs WHERE tenant_id = %s AND started_at >= now() - interval '1 hour' "
            "AND (error_code IS NULL OR NOT error_code = ANY(%s))", (w["tid"], list(NOT_COUNTED))).fetchall()
    assert counted == 0


async def test_an_admin_cannot_reset_their_own_password_or_second_factor(client):
    tid = make_tenant("Acme SOC")
    me = make_user("admin@acme.test", "tenant_admin", tid)
    await sign_in(client, "admin@acme.test")
    for path in ("reset-link", "reset-mfa"):
        r = await client.post(f"/api/v1/users/{me}/{path}", headers=H)
        assert r.status_code == 403 and r.json()["error"]["code"] == "cannot_change_self", r.text


async def test_wrong_current_passwords_lock_the_account(client):
    tid = make_tenant("Acme SOC")
    make_user("ana@acme.test", "analyst", tid, mfa_required=False)
    await sign_in(client, "ana@acme.test")
    for _ in range(5):
        r = await client.post("/api/v1/account/password", headers=H,
                              json={"current_password": "Wrong-Password-1", "new_password": "Another-Pass-123!"})
        assert r.json()["error"]["code"] in ("wrong_password", "rate_limited"), r.text
    r = await client.post("/api/v1/account/password", headers=H,
                          json={"current_password": PASSWORD, "new_password": "Another-Pass-123!"})
    assert r.status_code in (423, 429), r.text


async def test_a_locked_account_answers_like_a_wrong_password(client):
    make_user("lock@nexum.test", "super_admin")
    for _ in range(5):
        await client.post("/api/v1/auth/login", json={"email": "lock@nexum.test", "password": "Wrong-Password-1"})
    r = await client.post("/api/v1/auth/login", json={"email": "lock@nexum.test", "password": "Wrong-Password-1"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_credentials"
    r = await client.post("/api/v1/auth/login", json={"email": "lock@nexum.test", "password": PASSWORD})
    assert r.status_code == 423


async def test_a_user_without_a_password_is_invited_again_never_made_active(client):
    tid = make_tenant("Acme SOC")
    make_user("admin@acme.test", "tenant_admin", tid)
    ghost = make_user("ghost@acme.test", "analyst", tid, status="disabled")
    with owner_conn() as c:
        c.execute("UPDATE users SET password_hash = NULL WHERE id = %s", (ghost,))
    await sign_in(client, "admin@acme.test")
    u = (await client.get("/api/v1/users")).json()
    v = next(x for x in u if x["id"] == str(ghost))["version"]
    r = await client.patch(f"/api/v1/users/{ghost}", headers=H, json={"version": v, "status": "active"})
    assert r.status_code == 200 and r.json()["status"] == "invited"


async def test_a_withdrawn_invitation_can_be_given_again(client):
    """Withdrawn (the user is disabled), then enabled: the old link stays dead, a new one works."""
    tid = make_tenant("Acme SOC")
    make_user("admin@acme.test", "tenant_admin", tid)
    await sign_in(client, "admin@acme.test")
    made = (await client.post("/api/v1/users", json={"email": "new@acme.test", "display_name": "New", "role": "soc_lead"})).json()
    url, old = f"/api/v1/users/{made['user']['id']}", made["invitation"]["url"].split("token=")[1]
    off = await client.patch(url, json={"version": made["user"]["version"], "status": "disabled"})
    on = await client.patch(url, json={"version": off.json()["version"], "status": "active"})
    assert on.status_code == 200 and on.json()["status"] == "invited"
    new = (await client.post(f"{url}/invitation")).json()["url"].split("token=")[1]
    accept = "/api/v1/auth/invitations/accept"
    assert (await client.post(accept, json={"token": old, "password": PASSWORD})).status_code == 400
    assert (await client.post(accept, json={"token": new, "password": PASSWORD})).status_code == 204


async def test_a_closed_alarm_keeps_who_closed_it(client):
    w = world()
    await sign_in(client, "lead@acme.test")
    url = f"/api/v1/alarms/{w['alarm']}"
    a = (await client.post(f"{url}/take", headers=H, json={"version": (await client.get(url)).json()["version"]})).json()
    a = (await client.post(f"{url}/close", headers=H, json={"version": a["version"], "outcome": "benign",
                                                             "note": "Known."})).json()
    r = await client.post(f"{url}/release", headers=H, json={"version": a["version"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "alarm_closed"


async def test_an_outbox_resend_only_takes_its_route_kind(client):
    from app.core.errors import NotFound
    from app.services.context import Actor
    from app.sync import outbox
    w = world()
    item = uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO outbox (id, tenant_id, alarm_id, connector_id, kind, status, payload, attempts, "
                  "version, next_attempt_at, created_label) "
                  "VALUES (%s,%s,%s,%s,'source_update','dead','{}'::jsonb,1,1,now(),'x')",
                  (item, w["tid"], w["alarm"], w["k"]))
        [(lead,)] = c.execute("SELECT id FROM users WHERE email = 'lead@acme.test'").fetchall()
    actor = Actor(user_id=lead, tenant_id=w["tid"], role="soc_lead", label="lead")
    async with session_scope("tenant", w["tid"]) as db:
        with pytest.raises(NotFound):
            await outbox.resend(db, actor, w["alarm"], item, 1, "playbook_run")
        assert (await outbox.resend(db, actor, w["alarm"], item, 1, "source_update")).id == item


async def test_the_verdict_check_provider_must_be_available(client):
    world()
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    vc = {**t["effective"]["verdict_check"], "provider_id": str(uuid.uuid4())}
    r = await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"],
                                                                    "sections": {"verdict_check": vc}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "provider_not_found", r.text


async def test_the_journal_keeps_the_order_of_writing(client):
    from app.models import JournalEntry
    from app.services import alarms as alarm_service
    from app.services.context import system_actor
    w = world()
    async with session_scope("tenant", w["tid"]) as db:
        for n in range(6):
            db.add(JournalEntry(tenant_id=w["tid"], alarm_id=w["alarm"], author_label="Nexum", type="note",
                                body=f"entry {n}"))
        await db.commit()
    await sign_in(client, "lead@acme.test")
    bodies = [e["body"] for e in (await client.get(f"/api/v1/alarms/{w['alarm']}/journal")).json()
              if e["body"].startswith("entry ")]
    assert bodies == [f"entry {n}" for n in reversed(range(6))]
    assert alarm_service and system_actor


def test_every_audited_event_has_a_label_in_both_languages():
    import json
    from pathlib import Path

    from app.core.events import EVENTS
    root = Path(__file__).resolve().parents[2] / "frontend" / "src" / "i18n"
    audited = {name for name, spec in EVENTS.items() if spec.audit}
    for lang in ("en", "it"):
        labels = json.loads((root / f"{lang}.json").read_text())["audit_actions"]
        assert not audited - set(labels), (lang, sorted(audited - set(labels)))
