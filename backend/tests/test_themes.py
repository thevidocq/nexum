"""Interface themes: tenant default, user choice, who may change what."""

from tests.conftest import make_tenant, make_user, owner_conn, sign_in

H = {"X-Nexum-Client": "web"}


async def test_theme_follows_user_choice_then_tenant_default(client):
    tid = make_tenant("Acme")
    make_user("admin@acme.test", "tenant_admin", tid, mfa_required=False)
    make_user("ana@acme.test", "analyst", tid, mfa_required=False)

    await sign_in(client, "ana@acme.test")
    assert (await client.get("/api/v1/auth/me")).json()["theme"] == "dark"
    assert (await client.patch("/api/v1/account", json={"theme": "light"}, headers=H)).status_code == 204
    assert (await client.get("/api/v1/auth/me")).json()["theme"] == "light"
    assert (await client.patch("/api/v1/account", json={"theme": "pink"}, headers=H)).status_code == 422
    # Analysts cannot change the tenant default.
    assert (await client.get("/api/v1/settings")).status_code == 403

    await sign_in(client, "admin@acme.test")
    st = (await client.get("/api/v1/settings")).json()
    assert st["default_theme"] == "dark"
    r = await client.patch("/api/v1/settings", json={"version": st["version"], "default_theme": "grey"}, headers=H)
    assert r.status_code == 200 and r.json()["default_theme"] == "grey"
    assert (await client.get("/api/v1/auth/me")).json()["theme"] == "grey"  # no choice of their own
    stale = await client.patch("/api/v1/settings", json={"version": st["version"], "default_theme": "light"}, headers=H)
    assert stale.status_code == 409

    await sign_in(client, "ana@acme.test")
    assert (await client.get("/api/v1/auth/me")).json()["theme"] == "light"  # own choice wins
    with owner_conn() as c:
        actions = [r[0] for r in c.execute("SELECT action FROM audit_log WHERE tenant_id = %s ORDER BY id", (tid,))]
    assert actions.count("tenant.updated") == 1 and actions.count("user.updated") == 1
