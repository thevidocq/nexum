"""Alarm handling API: scope, queue, concurrency, state machine, closure, journal, analysis, connectors API."""

import asyncio
import os

import httpx
import psycopg
import pytest

from app.main import app
from tests.conftest import (
    HEADERS,
    make_alarm,
    make_connector,
    make_organization,
    make_tenant,
    make_user,
    owner_conn,
    sign_in,
)


def browser():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers=HEADERS)


def world():
    tid = make_tenant("Acme SOC")
    bo, en = make_organization(tid, "Banca Orizzonte"), make_organization(tid, "Energia Nord")
    k_bo, k_en = make_connector(tid, bo, "BO-PROD"), make_connector(tid, en, "EN-PROD")
    lead = make_user("lead@acme.test", "soc_lead", tid)
    ana = make_user("ana@acme.test", "analyst", tid)
    ben = make_user("ben@acme.test", "analyst", tid)
    view = make_user("view@acme.test", "viewer", tid)
    with owner_conn() as c:
        for uid in (ana, ben, view):
            c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s,%s,%s)", (uid, bo, tid))
    a1 = make_alarm(tid, bo, k_bo, "Impossible travel", "critical", minutes_ago=5)
    a2 = make_alarm(tid, bo, k_bo, "Encoded PowerShell", "high", minutes_ago=10)
    a3 = make_alarm(tid, en, k_en, "SSH brute force", "medium", minutes_ago=1)
    return dict(tid=tid, bo=bo, en=en, k_bo=k_bo, k_en=k_en, lead=lead, ana=ana, ben=ben, view=view, a1=a1, a2=a2, a3=a3)


async def test_queue_scope_order_filters_and_pagination(client):
    w = world()
    await sign_in(client, "ana@acme.test")
    page = (await client.get("/api/v1/alarms")).json()
    assert page["total"] == 2  # only Banca Orizzonte
    assert [i["title"] for i in page["items"]] == ["Impossible travel", "Encoded PowerShell"]  # by severity
    assert (await client.get(f"/api/v1/alarms/{w['a3']}")).status_code == 404  # out of scope looks absent
    p1 = (await client.get("/api/v1/alarms?limit=1&sort=newest")).json()
    p2 = (await client.get(f"/api/v1/alarms?limit=1&sort=newest&cursor={p1['next_cursor']}")).json()
    assert [p1["items"][0]["title"], p2["items"][0]["title"]] == ["Impossible travel", "Encoded PowerShell"]
    assert p2["next_cursor"] is None
    assert p1["total"] == 2 and p2["total"] is None  # counted once, with the first page
    assert (await client.get("/api/v1/alarms?severity=high")).json()["total"] == 1
    assert (await client.get("/api/v1/alarms?q=powershell")).json()["total"] == 1
    counts = (await client.get("/api/v1/alarms/counts")).json()
    assert counts == {"awaiting": 0, "needs_analyst": 0, "failed": 0, "running": 0, "open": 2, "unassigned": 2, "mine": 0,
                      "stalled": 0, "waiting_organization": 0, "escalated": 0, "closed_recent": 0, "all": 2}
    filtered = (await client.get("/api/v1/alarms/counts?severity=high&q=powershell")).json()
    assert filtered["open"] == filtered["all"] == 1  # the menu follows the filters
    # Severity menu: the other filters apply, the severity filter itself does not.
    sev = (await client.get("/api/v1/alarms/severity-counts?severity=high")).json()
    assert sev == {"critical": 1, "high": 1, "medium": 0, "low": 0}
    assert (await client.get("/api/v1/alarms/severity-counts?q=powershell")).json()["critical"] == 0
    with owner_conn() as c:
        c.execute("UPDATE alarms SET state = 'escalated' WHERE id = %s", (w["a2"],))
    assert (await client.get("/api/v1/alarms?view=escalated")).json()["total"] == 1

    async with browser() as lead:
        await sign_in(lead, "lead@acme.test")
        assert (await lead.get("/api/v1/alarms")).json()["total"] == 3  # tenant-wide


async def test_take_ownership_race_has_one_winner():
    w = world()
    async with browser() as a, browser() as b:
        await sign_in(a, "ana@acme.test")
        await sign_in(b, "ben@acme.test")
        ra, rb = await asyncio.gather(a.post(f"/api/v1/alarms/{w['a1']}/take"), b.post(f"/api/v1/alarms/{w['a1']}/take"))
        statuses = sorted([ra.status_code, rb.status_code])
        assert statuses == [200, 409]
        loser = ra if ra.status_code == 409 else rb
        assert loser.json()["error"]["code"] == "ownership_conflict"
        winner = (ra if ra.status_code == 200 else rb).json()
        assert winner["state"] == "acknowledged" and winner["owner"]["name"] in ("ana", "ben")


async def test_state_machine_close_and_reopen(client):
    w = world()
    await sign_in(client, "ana@acme.test")
    url = f"/api/v1/alarms/{w['a1']}"
    a = (await client.post(f"{url}/take")).json()
    r = await client.post(f"{url}/state", json={"version": a["version"], "state": "acknowledged"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_transition"
    a = (await client.post(f"{url}/state", json={"version": a["version"], "state": "escalated"})).json()
    stale = await client.post(f"{url}/state", json={"version": a["version"] - 1, "state": "waiting_organization"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"
    a = (await client.post(f"{url}/state", json={"version": a["version"], "state": "waiting_organization",
                                                  "note": "Asked the organization"})).json()
    assert a["state"] == "waiting_organization"
    r = await client.post(f"{url}/close", json={"version": a["version"], "outcome": "duplicate", "note": "dup"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "duplicate_of_required"
    r = await client.post(f"{url}/close", json={"version": a["version"], "outcome": "duplicate", "note": "Same",
                                                "duplicate_of": str(w["a2"])})
    assert r.status_code == 200 and r.json()["state"] == "closed" and r.json()["outcome"] == "duplicate"
    # Analysts cannot reopen; leads can.
    r = await client.post(f"{url}/reopen", json={"version": r.json()["version"], "note": "x"})
    assert r.status_code == 403
    async with browser() as lead:
        await sign_in(lead, "lead@acme.test")
        cur = (await lead.get(url)).json()
        r = await lead.post(f"{url}/reopen", json={"version": cur["version"], "note": "New evidence"})
        assert r.status_code == 200 and r.json()["state"] == "acknowledged" and r.json()["outcome"] is None
    events = [e["details"]["event"] for e in (await client.get(f"{url}/journal")).json() if e["details"]]
    assert events == ["reopened", "closed", "state_changed", "state_changed", "taken"]


async def test_only_owner_or_lead_changes_state_and_assign_respects_scope(client):
    w = world()
    await sign_in(client, "ana@acme.test")
    a = (await client.post(f"/api/v1/alarms/{w['a1']}/take")).json()
    async with browser() as ben:
        await sign_in(ben, "ben@acme.test")
        r = await ben.post(f"/api/v1/alarms/{w['a1']}/state", json={"version": a["version"], "state": "escalated"})
        assert r.status_code == 403 and r.json()["error"]["code"] == "not_owner"
        assert (await ben.post(f"/api/v1/alarms/{w['a1']}/assign",
                               json={"version": a["version"], "user_id": str(w["ben"])})).status_code == 403
    async with browser() as lead:
        await sign_in(lead, "lead@acme.test")
        names = [u["display_name"] for u in (await lead.get(f"/api/v1/alarms/{w['a3']}/assignees")).json()]
        assert names == ["lead"]  # analysts are not assigned to Energia Nord
        cur = (await lead.get(f"/api/v1/alarms/{w['a3']}")).json()
        r = await lead.post(f"/api/v1/alarms/{w['a3']}/assign", json={"version": cur["version"], "user_id": str(w["ana"])})
        assert r.status_code == 422 and r.json()["error"]["code"] == "assignee_out_of_scope"
        cur = (await lead.get(f"/api/v1/alarms/{w['a1']}")).json()
        r = await lead.post(f"/api/v1/alarms/{w['a1']}/assign", json={"version": cur["version"], "user_id": str(w["ben"])})
        assert r.status_code == 200 and r.json()["owner"]["name"] == "ben"


async def test_journal_idempotency_and_viewer_visibility(client):
    w = world()
    await sign_in(client, "ana@acme.test")
    url = f"/api/v1/alarms/{w['a1']}/journal"
    key = {"Idempotency-Key": "k-0123456789abcdef"}
    r1 = await client.post(url, json={"type": "note", "body": "Internal note"}, headers=key)
    r2 = await client.post(url, json={"type": "note", "body": "Internal note"}, headers=key)
    assert r1.status_code == r2.status_code == 201 and r1.json()["id"] == r2.json()["id"]
    await client.post(url, json={"type": "organization_communication", "body": "Called the organization",
                                 "organization_visible": True})
    assert len((await client.get(url)).json()) == 2
    async with browser() as v:
        await sign_in(v, "view@acme.test")
        entries = (await v.get(url)).json()
        assert [e["body"] for e in entries] == ["Called the organization"]
        assert (await v.post(url, json={"type": "note", "body": "x"})).status_code == 403


async def test_analyses_are_gone(client):
    """The analyst's assessment is the verdict, the closing outcome and the notes: no analyses any more."""
    w = world()
    await sign_in(client, "ana@acme.test")
    url = f"/api/v1/alarms/{w['a1']}/analysis"
    assert (await client.get(url)).status_code in (404, 405)
    assert (await client.post(url, json={"hypothesis": "x"})).status_code in (404, 405)


def test_migration_turns_analyses_into_notes():
    """0020: each analysis becomes a note of the alarm's timeline, same author and time; the table goes."""
    from alembic import command
    from alembic.config import Config

    w = world()
    here = os.path.dirname(os.path.dirname(__file__))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "migrations"))
    command.downgrade(cfg, "0019")
    try:
        with owner_conn() as c:
            c.execute("INSERT INTO analyses (id, tenant_id, alarm_id, hypothesis, evidence, impact, proposed_outcome, "
                      "note, author_label, created_at) VALUES (gen_random_uuid(), %s, %s, 'AiTM phishing', '  ', NULL, "
                      "'benign', 'Replaces the earlier one', 'Ana', '2026-12-01 10:00+00')", (w["tid"], w["a1"]))
    finally:
        command.upgrade(cfg, "head")
    with owner_conn() as c:
        assert c.execute("SELECT to_regclass('analyses')").fetchone()[0] is None
        row = c.execute("SELECT type, body, author_label, created_at, details->>'migrated_from' FROM journal_entries "
                        "WHERE alarm_id = %s AND details ? 'migrated_from'", (w["a1"],)).fetchone()
    assert row[0] == "note" and row[2] == "Ana" and row[4] == "analysis" and row[3].isoformat().startswith("2026-12-01")
    assert row[1] == ("Analysis\nProposed outcome: benign\nHypothesis: AiTM phishing\nNote: Replaces the earlier one")


async def test_related_alarms_share_an_entity_in_the_same_organization(client):
    w = world()
    a4 = make_alarm(w["tid"], w["bo"], w["k_bo"], "MFA denied", "low", minutes_ago=20)
    old = make_alarm(w["tid"], w["bo"], w["k_bo"], "Old sign-in", "critical", minutes_ago=60 * 24 * 40)
    with owner_conn() as c:
        rows = [(w["a1"], "account", "l.bianchi@acme.test"), (w["a1"], "ip", "185.212.47.19"),
                (w["a2"], "ip", "185.212.47.19"), (a4, "account", "L.Bianchi@acme.test"),
                (w["a3"], "ip", "185.212.47.19"),  # other organization: never related
                (old, "account", "l.bianchi@acme.test")]  # older than 30 days
        for aid, typ, val in rows:
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)",
                      (w["tid"], aid, typ, val))
        c.execute("UPDATE alarms SET state = 'closed', outcome = 'benign', closed_at = now() WHERE id = %s", (w["a2"],))
    await sign_in(client, "lead@acme.test")
    r = (await client.get(f"/api/v1/alarms/{w['a1']}/related")).json()
    assert r["total"] == 2 and r["days"] == 30
    # Open first (a4, low), then closed (a2, high); shared entity types, letter case ignored.
    assert [(i["title"], i["shared"]) for i in r["items"]] == [("MFA denied", ["account"]), ("Encoded PowerShell", ["ip"])]
    assert (await client.get(f"/api/v1/alarms/{w['a1']}/related?limit=1")).json()["total"] == 2
    page = (await client.get(f"/api/v1/alarms?view=all&related_to={w['a1']}")).json()
    assert sorted(i["title"] for i in page["items"]) == ["Encoded PowerShell", "MFA denied"]
    async with browser() as other:
        await sign_in(other, "ana@acme.test")
        assert (await other.get(f"/api/v1/alarms?related_to={w['a3']}")).status_code == 404  # out of scope


def test_journal_is_append_only():
    url = os.environ["NEXUM_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("SELECT set_config('app.scope', 'platform', false)")
        for sql in ("UPDATE journal_entries SET body = 'x'", "DELETE FROM journal_entries"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)


async def test_connectors_api_keeps_secrets_write_only(client, monkeypatch):
    tid = make_tenant("Conn SOC")
    cust = make_organization(tid, "Delta")
    make_user("admin@conn.test", "tenant_admin", tid)
    await sign_in(client, "admin@conn.test")
    types = (await client.get("/api/v1/connector-types")).json()
    by_type = {t["type"]: t for t in types}
    assert {"sentinel", "splunk", "secops"} <= set(by_type)
    assert all(any(f["kind"] == "secret" for f in t["fields"]) for t in by_type.values())
    settings = {"cloud": "public", "tenant_id": "t", "client_id": "c", "client_secret": "top-secret",
                "subscription_id": "s", "resource_group": "rg", "workspace_name": "ws"}
    r = await client.post("/api/v1/connectors", json={"type": "sentinel", "organization_id": str(cust), "name": "DL-PROD",
                                                      "settings": settings})
    assert r.status_code == 201, r.text
    c = r.json()
    assert "client_secret" not in c["settings"] and c["secrets_set"] == ["client_secret"]
    assert c["secret_hints"] == {"client_secret": "••••••••"}
    assert "top-secret" not in r.text
    # An empty secret on update keeps the stored one.
    r = await client.patch(f"/api/v1/connectors/{c['id']}", json={"version": c["version"],
                                                                 "settings": {**settings, "client_secret": ""}})
    assert r.status_code == 200 and r.json()["secrets_set"] == ["client_secret"]
    bad = await client.post("/api/v1/connectors", json={"type": "sentinel", "organization_id": str(cust), "name": "X",
                                                        "settings": {**settings, "cloud": "mars"}})
    assert bad.status_code == 422 and bad.json()["error"]["details"]["field"] == "cloud"

    # Test button: the stored settings are used against the (fake) source; the run is recorded.
    from app.services import connectors as svc
    from tests.sentinel_fake import FakeAzure

    fake = FakeAzure([])
    fake.token_status = 401
    real = svc.new_client
    monkeypatch.setattr(svc, "new_client", lambda transport=None: real(fake.transport()))
    r = await client.post(f"/api/v1/connectors/{c['id']}/test")
    assert r.status_code == 200 and r.json()["status"] == "failed" and r.json()["error_code"] == "auth_failed"
    errs = (await client.get(f"/api/v1/connectors/{c['id']}/errors")).json()
    assert errs[0]["http_status"] == 401

    # An organization with a connector cannot be deleted.
    r = await client.delete(f"/api/v1/organizations/{cust}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "organization_in_use"
    with owner_conn() as conn:
        actions = [r[0] for r in conn.execute("SELECT action FROM audit_log WHERE action LIKE 'connector.%%' ORDER BY id")]
    # The update changed nothing (an empty secret keeps the stored one), so it has no audit record.
    assert actions == ["connector.created", "connector.test.failed"]


async def test_connectors_follow_the_organization_scope(client):
    """An analyst limited to some organizations sees only their connectors, health and integration log."""
    w = world()
    await sign_in(client, "ana@acme.test")
    names = [c["name"] for c in (await client.get("/api/v1/connectors")).json()]
    assert names == ["BO-PROD"]
    for path in ("", "/runs", "/errors", "/quarantine"):
        assert (await client.get(f"/api/v1/connectors/{w['k_en']}{path}")).status_code == 404
        assert (await client.get(f"/api/v1/connectors/{w['k_bo']}{path}")).status_code == 200
    async with browser() as lead:
        await sign_in(lead, "lead@acme.test")
        assert len((await lead.get("/api/v1/connectors")).json()) == 2  # tenant-wide role


async def test_taking_an_alarm_you_own_is_a_no_op(client):
    w = world()
    await sign_in(client, "ana@acme.test")
    first = await client.post(f"/api/v1/alarms/{w['a1']}/take")
    again = await client.post(f"/api/v1/alarms/{w['a1']}/take")
    assert first.status_code == 200 and again.status_code == 200
    assert again.json()["version"] == first.json()["version"]
    with owner_conn() as c:
        taken = c.execute("SELECT count(*) FROM journal_entries WHERE alarm_id = %s AND details->>'event' = 'taken'",
                          (w["a1"],)).fetchone()[0]
    assert taken == 1


async def test_time_range_filters_on_the_source_time_else_the_arrival(client):
    from datetime import UTC, datetime, timedelta
    from urllib.parse import quote
    w = world()
    with owner_conn() as c:  # a1 detected by the source two days ago, arrived now; a2 has no source time
        c.execute("UPDATE alarms SET source_created_at = now() - interval '2 days' WHERE id = %s", (w["a1"],))
        c.execute("UPDATE alarms SET source_created_at = NULL WHERE id = %s", (w["a2"],))
    await sign_in(client, "ana@acme.test")
    now = datetime.now(UTC)
    since = quote((now - timedelta(hours=1)).isoformat())
    titles = [i["title"] for i in (await client.get(f"/api/v1/alarms?from={since}")).json()["items"]]
    assert titles == ["Encoded PowerShell"]
    until = quote((now - timedelta(days=1)).isoformat())
    assert [i["title"] for i in (await client.get(f"/api/v1/alarms?to={until}")).json()["items"]] == ["Impossible travel"]
    assert (await client.get(f"/api/v1/alarms/severity-counts?from={since}")).json()["critical"] == 0
    r = await client.get(f"/api/v1/alarms?from={since}&to={until}")  # the end before the start
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_time_range"
    r = await client.get("/api/v1/alarms?from=2026-12-01T10:00:00")  # no time zone
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_time_range"


async def test_bulk_assign_and_close_skip_what_cannot_be_acted_on(client):
    w = world()
    await sign_in(client, "lead@acme.test")  # soc_lead can assign to anyone and close
    # One already closed, so it is skipped by both actions.
    await client.post(f"/api/v1/alarms/{w['a2']}/take")
    await client.post(f"/api/v1/alarms/{w['a2']}/close", json={"version": 2, "outcome": "benign", "note": "ok"})
    ids = [str(w["a1"]), str(w["a2"]), str(w["a3"])]
    # Bulk assign a1+a3 to ana (a2 closed -> skipped)
    r = await client.post("/api/v1/alarms/bulk", json={"action": "assign", "alarm_ids": ids, "user_id": str(w["lead"])})
    body = r.json()
    assert r.status_code == 200 and body["done"] == 2 and str(w["a2"]) in body["skipped"]
    assert (await client.get(f"/api/v1/alarms/{w['a1']}")).json()["owner"]["id"] == str(w["lead"])
    # ana is scoped to Banca Orizzonte only: assigning the Energia Nord alarm to her is skipped
    r = await client.post("/api/v1/alarms/bulk", json={"action": "assign", "alarm_ids": [str(w["a3"])], "user_id": str(w["ana"])})
    assert r.json()["done"] == 0 and str(w["a3"]) in r.json()["skipped"]
    # Bulk close the two open ones
    r = await client.post("/api/v1/alarms/bulk", json={"action": "close", "alarm_ids": ids,
                                                       "outcome": "false_positive", "note": "noisy rule"})
    body = r.json()
    assert body["done"] == 2 and str(w["a2"]) in body["skipped"]
    assert (await client.get(f"/api/v1/alarms/{w['a1']}")).json()["state"] == "closed"
    # close needs an outcome and a note
    assert (await client.post("/api/v1/alarms/bulk", json={"action": "close", "alarm_ids": [str(w["a3"])]})).status_code == 422


async def test_bulk_close_denied_to_viewer(client):
    w = world()
    await sign_in(client, "view@acme.test")
    r = await client.post("/api/v1/alarms/bulk", json={"action": "close", "alarm_ids": [str(w["a1"])],
                                                       "outcome": "benign", "note": "x"})
    assert r.status_code == 403


async def test_stalled_view_lists_owned_untouched_alarms_and_release(client):
    from datetime import UTC, datetime, timedelta
    w = world()
    await sign_in(client, "ana@acme.test")
    await client.post(f"/api/v1/alarms/{w['a1']}/take")
    # Push its last owner activity back 10 hours.
    with owner_conn() as c:
        c.execute("UPDATE alarms SET owner_active_at = %s WHERE id = %s",
                  (datetime.now(UTC) - timedelta(hours=10), w["a1"]))
        c.execute("UPDATE tenants SET stalled_warn_hours = 4 WHERE id = %s", (w["tid"],))
    page = (await client.get("/api/v1/alarms?view=stalled")).json()
    assert [i["id"] for i in page["items"]] == [str(w["a1"])]
    assert page["items"][0]["stalled_hours"] >= 9
    assert (await client.get("/api/v1/alarms/counts")).json()["stalled"] == 1
    assert sum((await client.get("/api/v1/alarms/severity-counts?view=stalled")).json().values()) == 1
    # With the feature off, the view is empty.
    with owner_conn() as c:
        c.execute("UPDATE tenants SET stalled_warn_hours = 0 WHERE id = %s", (w["tid"],))
    assert (await client.get("/api/v1/alarms?view=stalled")).json()["total"] == 0
    # Auto-release when configured.
    from app.core.db import session_scope
    from app.services.stalled import release_stalled
    with owner_conn() as c:
        c.execute("UPDATE tenants SET stalled_warn_hours = 4, stalled_release_hours = 8 WHERE id = %s", (w["tid"],))
    async with session_scope("platform") as db:
        assert (await release_stalled(db))["released"] == 1
    got = (await client.get(f"/api/v1/alarms/{w['a1']}")).json()
    assert got["owner"] is None and got["state"] == "new"


async def test_tenant_settings_expose_and_validate_stalled(client):
    w = world()
    await sign_in(client, "admin@acme.test") if False else None
    # tenant_admin
    make_user("admin@acme.test", "tenant_admin", w["tid"])
    await sign_in(client, "admin@acme.test")
    s = (await client.get("/api/v1/settings")).json()
    assert s["stalled_warn_hours"] == 4 and s["stalled_release_hours"] == 0
    r = await client.patch("/api/v1/settings", json={"version": s["version"], "stalled_warn_hours": 6})
    assert r.status_code == 200 and r.json()["stalled_warn_hours"] == 6
    with owner_conn() as c:  # who changed it is in the audit log
        changes = c.execute("SELECT changes FROM audit_log WHERE action = 'tenant.updated'").fetchone()[0]
    assert changes == {"stalled_warn_hours": [4, 6]}
    # release without a warning time is rejected
    s = (await client.get("/api/v1/settings")).json()
    bad = await client.patch("/api/v1/settings", json={"version": s["version"], "stalled_warn_hours": 0,
                                                       "stalled_release_hours": 24})
    assert bad.status_code == 422


async def test_the_queue_sorts_by_every_column_both_ways_and_across_pages(client):
    w = world()
    a4 = make_alarm(w["tid"], w["bo"], w["k_bo"], "audit policy", "low", minutes_ago=20)
    ids = {w["a1"]: ("#1000", "ana"), w["a2"]: ("#999", "ben"), w["a3"]: ("#20", None), a4: (None, None)}
    with owner_conn() as c:
        for aid, (ref, owner) in ids.items():
            c.execute("UPDATE alarms SET external_ref = %s, owner_id = %s, source_created_at = NULL WHERE id = %s",
                      (ref, w[owner] if owner else None, aid))
        c.execute("UPDATE alarms SET state = 'escalated' WHERE id = %s", (w["a1"],))
        c.execute("UPDATE users SET display_name = email")
    await sign_in(client, "lead@acme.test")

    async def order(sort):
        whole = [i["id"] for i in (await client.get("/api/v1/alarms", params={"sort": sort})).json()["items"]]
        paged, cursor = [], None
        while True:
            params = {"sort": sort, "limit": 1} | ({"cursor": cursor} if cursor else {})
            page = (await client.get("/api/v1/alarms", params=params)).json()
            paged += [i["id"] for i in page["items"]]
            cursor = page["next_cursor"]
            if not cursor:
                break
        assert paged == whole and len(whole) == 4, sort  # no row lost or repeated between pages
        names = {str(w["a1"]): 1, str(w["a2"]): 2, str(w["a3"]): 3, str(a4): 4}
        return [names[i] for i in whole]

    assert await order("title") == [4, 2, 1, 3] and await order("-title") == [3, 1, 2, 4]  # whatever the case
    assert await order("id") == [3, 2, 1, 4] and await order("-id") == [1, 2, 3, 4]  # as numbers, none last
    assert await order("-severity") == [1, 2, 3, 4] and await order("severity") == [4, 3, 2, 1]
    assert await order("age") == [3, 1, 2, 4] and await order("-age") == [4, 2, 1, 3]
    assert await order("owner") == [1, 2, 3, 4] and await order("-owner") == [2, 1, 3, 4]  # unassigned last
    assert await order("state") == [3, 2, 4, 1] and await order("-state") == [1, 3, 2, 4]
    for column in ("case", "verdict"):
        assert await order(column) == await order(f"-{column}") == [3, 1, 2, 4]  # empty: the newest first
    assert "invalid_sort" in (await client.get("/api/v1/alarms", params={"sort": "password"})).text
    assert (await client.get("/api/v1/alarms", params={"sort": "title", "cursor": "WzFd"})).status_code == 422


async def test_a_double_click_gets_the_first_answer(client):
    """The same Idempotency-Key while the first request is under way: one entry, the same answer, no error."""
    w = world()
    await sign_in(client, "ana@acme.test")
    url = f"/api/v1/alarms/{w['a1']}/journal"
    answers = await asyncio.gather(*(client.post(url, json={"type": "note", "body": "Called the user"},
                                                 headers={"Idempotency-Key": "k-double-click-0001"}) for _ in range(5)))
    assert [r.status_code for r in answers] == [201] * 5 and len({r.json()["id"] for r in answers}) == 1
    assert len((await client.get(url)).json()) == 1


async def test_a_key_used_again_with_other_content_is_refused(client):
    """The first answer would say that the second text is stored."""
    w = world()
    await sign_in(client, "ana@acme.test")
    url, key = f"/api/v1/alarms/{w['a1']}/journal", {"Idempotency-Key": "k-other-content-01"}
    assert (await client.post(url, json={"type": "note", "body": "First"}, headers=key)).status_code == 201
    r = await client.post(url, json={"type": "note", "body": "Second"}, headers=key)
    assert r.status_code == 422 and r.json()["error"]["code"] == "idempotency_key_reused"
    assert (await client.post(url, json={"type": "note", "body": "First"}, headers=key)).status_code == 201
    with owner_conn() as c:
        c.execute("UPDATE users SET role = 'tenant_admin' WHERE email = 'lead@acme.test'")
    async with browser() as admin:
        await sign_in(admin, "lead@acme.test")
        body = {"type": "sentinel", "organization_id": str(w["bo"]), "name": "NEW", "settings": {
            "cloud": "public", "tenant_id": "t", "client_id": "c", "client_secret": "top-secret-value",
            "subscription_id": "s", "resource_group": "g", "workspace_name": "w", "workspace_id": "i"}}
        first, again = [await admin.post("/api/v1/connectors", json=body, headers=key) for _ in range(2)]
        assert first.status_code == again.status_code == 201 and first.json()["id"] == again.json()["id"], first.text
        r = await admin.post("/api/v1/connectors", json={**body, "name": "OTHER"}, headers=key)
        assert r.status_code == 422 and r.json()["error"]["code"] == "idempotency_key_reused"
    with owner_conn() as c:
        assert "top-secret" not in str(c.execute("SELECT request, response FROM idempotency_keys").fetchall())


async def test_a_long_reference_and_title_do_not_stop_the_work(client):
    """The audit record names the alarm in at most the characters its column holds."""
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE alarms SET external_ref = %s, title = %s WHERE id = %s", ("R" * 100, "T" * 500, w["a1"]))
    await sign_in(client, "ana@acme.test")
    assert (await client.post(f"/api/v1/alarms/{w['a1']}/take")).status_code == 200


async def test_the_search_finds_parts_of_values_and_never_leaves_the_tenant(client):
    """`search_alarms` reads without the policies of the tables (migration 0055): the tenant is checked by the function."""
    w = world()
    other = make_tenant("Other SOC")
    org = make_organization(other, "Other Bank")
    theirs = make_alarm(other, org, make_connector(other, org, "OT"), "Impossible travel", "high")
    with owner_conn() as c:
        for tid, alarm in ((w["tid"], w["a2"]), (other, theirs)):
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) "
                      "VALUES (%s, %s, 'host', '100%%_SRV\\A.corp')", (tid, alarm))
        c.execute("UPDATE alarms SET external_ref = '#77', external_id = 'ext-9' WHERE id = %s", (w["a1"],))
    await sign_in(client, "lead@acme.test")

    async def found(q: str) -> set[str]:
        return {i["id"] for i in (await client.get("/api/v1/alarms", params={"q": q, "view": "all"})).json()["items"]}

    assert await found("impossible") == {str(w["a1"])} and await found("SRV\\a.C") == {str(w["a2"])}
    assert await found("0%_s") == {str(w["a2"])} and await found("0%S") == await found("0_S") == set()  # not wildcards
    assert await found("77") == await found("#77") == await found("ext-9") == {str(w["a1"])}
    assert await found("a") >= {str(w["a1"])}  # shorter than a trigram
    import psycopg as pg
    url = os.environ["NEXUM_DATABASE_URL"].replace("+psycopg", "")
    with pg.connect(url) as c:
        for scope, tid, rows in (("tenant", w["tid"], 0), ("none", "", 0), ("tenant", other, 1), ("platform", "", 1)):
            c.execute("SELECT set_config('app.scope', %s, true), set_config('app.tenant_id', %s, true)", (scope, str(tid)))
            n = c.execute("SELECT count(*) FROM search_alarms(%s, 'impossible', '%%impossible%%', true)", (other,)).fetchone()[0]
            assert n == rows, (scope, tid)
            c.rollback()
