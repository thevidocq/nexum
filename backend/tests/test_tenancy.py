"""Tenant isolation (row-level security), administration flows, permissions, audit chain."""

import asyncio
import os
import uuid

import psycopg
import pytest

from app.core.db import session_scope
from app.services import audit, users
from tests.conftest import PASSWORD, make_organization, make_tenant, make_user, owner_conn, sign_in
from tests.test_alarms import browser

APP_URL = lambda: os.environ["NEXUM_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")  # noqa: E731


def app_conn(scope: str, tenant_id: uuid.UUID | None = None) -> psycopg.Connection:
    c = psycopg.connect(APP_URL(), autocommit=True)
    c.execute("SELECT set_config('app.scope', %s, false), set_config('app.tenant_id', %s, false)",
              (scope, str(tenant_id or "")))
    return c


def test_row_level_security_isolates_tenants():
    a, b = make_tenant("Tenant A"), make_tenant("Tenant B")
    make_organization(a, "Alpha"), make_organization(b, "Beta")
    with app_conn("tenant", a) as c:
        assert [r[0] for r in c.execute("SELECT name FROM organizations")] == ["Alpha"]
        assert [r[0] for r in c.execute("SELECT name FROM tenants")] == ["Tenant A"]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("INSERT INTO organizations (id, tenant_id, name, code, active, version) "
                      "VALUES (gen_random_uuid(), %s, 'Sneaky', 'SNK', true, 1)", (b,))
        assert c.execute("UPDATE organizations SET name = 'X' WHERE tenant_id = %s", (b,)).rowcount == 0
    with app_conn("none") as c:
        assert c.execute("SELECT count(*) FROM organizations").fetchone()[0] == 0
    with app_conn("platform") as c:
        assert c.execute("SELECT count(*) FROM organizations").fetchone()[0] == 2


async def test_tenant_onboarding_and_administration(client):
    make_user("root@nexum.test", "super_admin")
    await sign_in(client, "root@nexum.test")
    r = await client.post("/api/v1/platform/tenants", json={
        "name": "Acme SOC", "slug": "acme-soc", "default_language": "it",
        "admin_email": "lead@acme.test", "admin_name": "Lead"})
    assert r.status_code == 201, r.text
    invite_url = r.json()["admin_invitation"]["url"]
    assert invite_url.startswith("https://nexum.test/invite#token=")
    token = invite_url.split("token=")[1]
    await client.post("/api/v1/auth/logout")

    info = await client.post("/api/v1/auth/invitations/info", json={"token": token})
    assert info.json()["email"] == "lead@acme.test"
    r = await client.post("/api/v1/auth/invitations/accept", json={"token": token, "password": "weak"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "password_too_short"
    r = await client.post("/api/v1/auth/invitations/accept", json={"token": token, "password": PASSWORD, "language": "en"})
    assert r.status_code == 204
    r = await client.post("/api/v1/auth/invitations/accept", json={"token": token, "password": PASSWORD})
    assert r.status_code == 400 and r.json()["error"]["code"] == "link_invalid"

    await sign_in(client, "lead@acme.test")
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["role"] == "tenant_admin" and me["tenant_name"] == "Acme SOC" and me["language"] == "en"  # chosen at first access

    c1 = (await client.post("/api/v1/organizations", json={"name": "Banca Orizzonte", "code": "bo"})).json()
    c2 = (await client.post("/api/v1/organizations", json={"name": "Energia Nord", "code": "EN"})).json()
    assert c1["code"] == "BO"
    dup = await client.post("/api/v1/organizations", json={"name": "Banca Orizzonte", "code": "BO2"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "organization_exists"

    r = await client.post("/api/v1/users", json={"email": "ana@acme.test", "display_name": "Ana", "role": "analyst",
                                                 "organization_ids": [c1["id"]]})
    assert r.status_code == 201, r.text
    analyst = r.json()["user"]
    analyst_token = r.json()["invitation"]["url"].split("token=")[1]

    # Optimistic locking: a stale version is refused.
    r = await client.patch(f"/api/v1/organizations/{c2['id']}", json={"version": 1, "description": "Utility"})
    assert r.status_code == 200 and r.json()["version"] == 2
    r = await client.patch(f"/api/v1/organizations/{c2['id']}", json={"version": 1, "description": "Again"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "version_conflict"

    # A user cannot change their own role.
    me_id = me["id"]
    users = (await client.get("/api/v1/users")).json()
    mine = next(u for u in users if u["id"] == me_id)
    r = await client.patch(f"/api/v1/users/{me_id}", json={"version": mine["version"], "role": "analyst"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "cannot_change_self"
    await client.post("/api/v1/auth/logout")

    # The analyst sees only the assigned organization and cannot manage organizations.
    await client.post("/api/v1/auth/invitations/accept", json={"token": analyst_token, "password": PASSWORD})
    await sign_in(client, "ana@acme.test")
    names = [c["name"] for c in (await client.get("/api/v1/organizations")).json()]
    assert names == ["Banca Orizzonte"]
    r = await client.post("/api/v1/organizations", json={"name": "X", "code": "X"})
    assert r.status_code == 403 and r.json()["error"]["details"]["permission"] == "organization.manage"
    assert (await client.get("/api/v1/audit")).status_code == 403

    with owner_conn() as c:
        rows = c.execute("SELECT action, outcome FROM audit_log WHERE action = 'access.denied'").fetchall()
    assert len(rows) == 2 and all(o == "denied" for _, o in rows)
    assert analyst["organization_ids"] == [c1["id"]]


async def test_scope_change_revokes_sessions(client):
    tid = make_tenant("Scope SOC")
    cid = make_organization(tid, "Gamma")
    make_user("admin@scope.test", "tenant_admin", tid)
    uid = make_user("viewer@scope.test", "viewer", tid)

    import httpx

    from app.main import app
    from tests.conftest import HEADERS

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers=HEADERS) as viewer:
        await sign_in(viewer, "viewer@scope.test")
        assert (await viewer.get("/api/v1/organizations")).json() == []
        await sign_in(client, "admin@scope.test")
        r = await client.patch(f"/api/v1/users/{uid}", json={"version": 1, "organization_ids": [str(cid)]})
        assert r.status_code == 200 and r.json()["organization_ids"] == [str(cid)]
        assert (await viewer.get("/api/v1/auth/me")).status_code == 401


async def test_audit_chain_detects_tampering(client):
    make_user("root@nexum.test", "super_admin")
    await sign_in(client, "root@nexum.test")
    for i in range(3):
        await client.post("/api/v1/platform/tenants", json={
            "name": f"T{i}x", "slug": f"t{i}-soc", "admin_email": f"a{i}@t.test", "admin_name": "A"})
    async with session_scope("platform") as db:
        ok, checked, _ = await audit.verify_chain(db, None)
    assert ok and checked == 5  # enrolment, sign-in, 3 tenants (the invitations are in each tenant chain)

    page = (await client.get("/api/v1/audit?limit=2")).json()
    assert len(page["items"]) == 2 and page["next_before_id"]
    csv = await client.get("/api/v1/audit/export.csv")
    assert csv.status_code == 200 and csv.text.startswith("id,ts,")

    with owner_conn() as c:
        target = c.execute("SELECT id FROM audit_log WHERE tenant_id IS NULL ORDER BY id OFFSET 2 LIMIT 1").fetchone()[0]
        c.execute("UPDATE audit_log SET target_label = 'forged' WHERE id = %s", (target,))
    async with session_scope("platform") as db:
        ok, _, broken = await audit.verify_chain(db, None)
    assert not ok and broken == target


async def test_every_tenant_setting_changed_is_audited(client):
    """The hours after which an untouched alarm is stalled, and released, too: they take alarms from their owners."""
    tid = make_tenant("Stalled SOC")
    make_user("admin@stalled.test", "tenant_admin", tid)
    await sign_in(client, "admin@stalled.test")
    before = (await client.get("/api/v1/settings")).json()
    r = await client.patch("/api/v1/settings", json={"version": before["version"], "stalled_warn_hours": 6,
                                                      "stalled_release_hours": 48})
    assert r.status_code == 200
    changed = [i["changes"] for i in (await client.get("/api/v1/audit?action=tenant.updated")).json()["items"]]
    assert changed == [{"stalled_warn_hours": [before["stalled_warn_hours"], 6],
                        "stalled_release_hours": [before["stalled_release_hours"], 48]}]


async def test_administrators_are_disabled_and_reset_from_the_platform(client):
    """A super admin who leaves, or an only tenant admin without the second factor, were helped only in the database."""
    make_user("root@nexum.test", "super_admin")
    left = make_user("left@nexum.test", "super_admin")
    tid = make_tenant("Acme SOC")
    admin, analyst = make_user("admin@acme.test", "tenant_admin", tid), make_user("ana@acme.test", "analyst", tid)
    async with browser() as other:
        await sign_in(other, "left@nexum.test")
        me = await sign_in_and_read(client, "root@nexum.test")
        at = "/api/v1/platform/users"
        version = next(u for u in (await client.get("/api/v1/platform/admins")).json() if u["id"] == str(left))["version"]
        r = await client.patch(f"{at}/{left}", json={"version": version, "status": "disabled"})
        assert r.status_code == 200 and r.json()["status"] == "disabled", r.text
        assert (await other.get("/api/v1/auth/me")).status_code == 401  # their sessions end
    stale = await client.patch(f"{at}/{left}", json={"version": version, "status": "active"})
    assert stale.json()["error"]["code"] == "version_conflict"
    back = await client.patch(f"{at}/{left}", json={"version": r.json()["version"], "status": "active"})
    assert back.json()["status"] == "active"
    for path, body in (("", {"version": me["version"], "status": "disabled"}), ("/reset-mfa", None), ("/reset-link", None)):
        r = await client.request("POST" if path else "PATCH", f"{at}/{me['id']}{path}", json=body)
        assert r.status_code == 403 and r.json()["error"]["code"] == "cannot_change_self"  # nobody locks themselves out
    assert (await client.post(f"{at}/{admin}/reset-mfa")).status_code == 204
    assert "token=" in (await client.post(f"{at}/{admin}/reset-link")).json()["url"]
    for path, body in (("", {"version": 1, "status": "disabled"}), ("/reset-mfa", None), ("/reset-link", None)):
        r = await client.request("POST" if path else "PATCH", f"{at}/{analyst}{path}", json=body)
        assert r.status_code == 404  # the other users are their tenant's
    with owner_conn() as c:
        chains = {a: t for a, t in c.execute(
            "SELECT action, tenant_id FROM audit_log WHERE action IN ('user.disabled', 'auth.mfa.reset')")}
    assert chains == {"user.disabled": None, "auth.mfa.reset": tid}


async def test_one_super_admin_always_stays_active(client):
    from app.core.errors import Conflict
    from app.services.context import Actor
    a, b = make_user("a@nexum.test", "super_admin"), make_user("b@nexum.test", "super_admin")

    async def disable(by, who):
        async with session_scope("platform") as db:
            await users.set_administrator_status(db, Actor(user_id=by, tenant_id=None, role="super_admin", label="x"), who,
                                                 version=1, status="disabled")
            await db.commit()
    done = await asyncio.gather(disable(a, b), disable(b, a), return_exceptions=True)
    assert sorted(type(x) for x in done if x is not None) == [Conflict] and done.count(None) == 1
    assert next(x for x in done if x is not None).code == "last_super_admin"
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM users WHERE status = 'active'").fetchone()[0] == 1


async def sign_in_and_read(client, email: str) -> dict:
    await sign_in(client, email)
    return next(u for u in (await client.get("/api/v1/platform/admins")).json() if u["email"] == email)
