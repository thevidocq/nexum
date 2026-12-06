"""Sign-in with password and TOTP, replay protection, lockout, sessions, CSRF."""

import psycopg
import pytest

from tests.conftest import (
    HEADERS,
    PASSWORD,
    forget_totp_step,
    make_tenant,
    make_user,
    owner_conn,
    sign_in,
    totp_code,
)


async def test_first_sign_in_enrols_totp_then_requires_it(client):
    make_user("root@nexum.test", "super_admin")
    r = await client.post("/api/v1/auth/login", json={"email": "ROOT@nexum.test", "password": PASSWORD})
    body = r.json()
    assert r.status_code == 200 and body["step"] == "mfa" and body["enroll"] is True
    assert body["otpauth_uri"].startswith("otpauth://totp/Nexum:")
    assert body["qr_svg"].startswith("<svg")
    secret = body["secret"]

    # Wrong code: refused, counted.
    r = await client.post("/api/v1/auth/mfa", json={"challenge": body["challenge"], "code": "000000"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_code"

    r = await client.post("/api/v1/auth/mfa", json={"challenge": body["challenge"], "code": totp_code(secret)})
    assert r.status_code == 200 and "nexum_session" in r.cookies
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["role"] == "super_admin" and me["mfa_enabled"] is True and "platform.manage" in me["permissions"]

    # Next sign-in asks for the code (no new enrolment); the same code cannot be used twice.
    r = await client.post("/api/v1/auth/login", json={"email": "root@nexum.test", "password": PASSWORD})
    body = r.json()
    assert body["enroll"] is False and body["secret"] is None
    r = await client.post("/api/v1/auth/mfa", json={"challenge": body["challenge"], "code": totp_code(secret)})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_code"


async def test_wrong_password_and_unknown_email_look_the_same(client):
    make_user("a@nexum.test", "super_admin")
    r1 = await client.post("/api/v1/auth/login", json={"email": "a@nexum.test", "password": "Wrong-Password-1"})
    r2 = await client.post("/api/v1/auth/login", json={"email": "nobody@nexum.test", "password": "Wrong-Password-1"})
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["error"]["code"] == r2.json()["error"]["code"] == "invalid_credentials"


async def test_lockout_after_repeated_failures(client):
    make_user("lock@nexum.test", "super_admin")
    for _ in range(5):
        await client.post("/api/v1/auth/login", json={"email": "lock@nexum.test", "password": "Wrong-Password-1"})
    r = await client.post("/api/v1/auth/login", json={"email": "lock@nexum.test", "password": PASSWORD})
    assert r.status_code == 423 and r.json()["error"]["code"] == "account_locked"
    with owner_conn() as c:
        actions = [row[0] for row in c.execute("SELECT action FROM audit_log ORDER BY id")]
    assert actions.count("auth.login.failed") >= 6 and "auth.login.locked" in actions


async def test_suspended_tenant_cannot_sign_in(client):
    tid = make_tenant("Acme SOC")
    make_user("ta@acme.test", "tenant_admin", tid)
    with owner_conn() as c:
        c.execute("UPDATE tenants SET status = 'suspended' WHERE id = %s", (tid,))
    r = await client.post("/api/v1/auth/login", json={"email": "ta@acme.test", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "tenant_suspended"


async def test_logout_and_session_revocation(client):
    make_user("s@nexum.test", "super_admin")
    await sign_in(client, "s@nexum.test")
    assert (await client.get("/api/v1/auth/me")).status_code == 200
    sessions = (await client.get("/api/v1/account/sessions")).json()
    assert len(sessions) == 1 and sessions[0]["current"] is True
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    r = await client.get("/api/v1/auth/me")
    assert r.status_code == 401


async def test_password_change_revokes_other_sessions(client):
    import httpx

    from app.main import app

    make_user("p@nexum.test", "super_admin")
    secret = await sign_in(client, "p@nexum.test")
    transport = httpx.ASGITransport(app=app, client=("10.9.9.9", 1))
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=HEADERS) as other:
        forget_totp_step("p@nexum.test")
        await sign_in(other, "p@nexum.test", secret=secret)
        r = await client.post("/api/v1/account/password",
                              json={"current_password": PASSWORD, "new_password": "Another-Secret-77"})
        assert r.status_code == 204
        assert (await client.get("/api/v1/auth/me")).status_code == 200
        assert (await other.get("/api/v1/auth/me")).status_code == 401


async def test_csrf_header_required():
    import httpx

    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as bare:
        r = await bare.post("/api/v1/auth/login", json={"email": "x@y.z", "password": "x"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_header_missing"
    assert r.headers["x-request-id"]


async def test_request_id_propagates(client):
    r = await client.get("/api/v1/auth/me", headers={"X-Request-ID": "abcdef0123456789"})
    assert r.status_code == 401
    assert r.headers["x-request-id"] == "abcdef0123456789"
    assert r.json()["error"]["request_id"] == "abcdef0123456789"


async def test_health(client):
    r = await client.get("/health/ready")
    assert r.status_code == 200 and r.json()["checks"] == {"database": "ok", "redis": "ok"}
    r = await client.get("/metrics")
    assert r.status_code == 200 and b"nexum_http_requests_total" in r.content


def test_app_role_cannot_rewrite_audit_log():
    import os

    with owner_conn() as c:
        c.execute("INSERT INTO audit_log (actor_type, action, outcome, hash) VALUES ('system','x','succeeded','h')")
    url = os.environ["NEXUM_DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(url, autocommit=True) as app_conn:
        app_conn.execute("SELECT set_config('app.scope', 'platform', false)")
        for sql in ("UPDATE audit_log SET action = 'y'", "DELETE FROM audit_log"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                app_conn.execute(sql)
