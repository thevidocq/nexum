"""The alarm queue as each user left it: saved on their account, returned at sign-in."""

from tests.conftest import make_tenant, make_user, owner_conn, sign_in

H = {"X-Nexum-Client": "web"}


async def test_alarm_queue_state_is_saved_per_user_and_returned_at_sign_in(client):
    tid = make_tenant("Acme")
    make_user("ana@acme.test", "analyst", tid, mfa_required=False)
    make_user("bob@acme.test", "analyst", tid, mfa_required=False)

    await sign_in(client, "ana@acme.test")
    assert (await client.get("/api/v1/auth/me")).json()["alarm_queue_state"] is None  # first sign-in: the Open view
    state = {"view": "needs_analyst", "sort": "newest", "severity": ["high", "critical"]}
    assert (await client.put("/api/v1/account/alarm-queue", json=state, headers=H)).status_code == 204
    saved = (await client.get("/api/v1/auth/me")).json()["alarm_queue_state"]
    assert saved["view"] == "needs_analyst" and saved["severity"] == ["high", "critical"]
    assert saved["sort"] == "age"  # the order of the former menu, as the column it is now
    assert (await client.put("/api/v1/account/alarm-queue", json={"sort": "password"}, headers=H)).status_code == 422
    # Unknown views and fields are refused; the search text is not part of it.
    assert (await client.put("/api/v1/account/alarm-queue", json={"view": "secret"}, headers=H)).status_code == 422
    assert (await client.put("/api/v1/account/alarm-queue", json={"q": "x"}, headers=H)).status_code == 422

    await sign_in(client, "bob@acme.test")
    assert (await client.get("/api/v1/auth/me")).json()["alarm_queue_state"] is None  # each user their own

    # A stored state that no longer validates (a view removed since) starts again from Open.
    with owner_conn() as c:
        c.execute("UPDATE users SET alarm_queue_state = '{\"view\": \"gone\"}' WHERE email = 'bob@acme.test'")
    assert (await client.get("/api/v1/auth/me")).json()["alarm_queue_state"] is None
    # A display preference: no audit record.
    with owner_conn() as c:
        actions = [r[0] for r in c.execute("SELECT action FROM audit_log WHERE tenant_id = %s", (tid,))]
    assert "user.updated" not in actions
