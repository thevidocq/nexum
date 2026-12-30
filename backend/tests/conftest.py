"""Test setup: a dedicated PostgreSQL database migrated from scratch, a Redis database, the ASGI app.

Requires PostgreSQL and Redis. Environment (defaults suit a local install and the CI services):

    NEXUM_TEST_PG_HOST / NEXUM_TEST_PG_PORT     localhost / 5432
    NEXUM_TEST_OWNER_USER / _PASSWORD           nexum / nexum    (owner role, CREATEDB)
    NEXUM_TEST_APP_USER / _PASSWORD             nexum_app / nexum_app (application role, must exist)
    NEXUM_TEST_REDIS_URL                        redis://localhost:6379/15
"""

import os
import time
import uuid

import psycopg
import pyotp
import pytest
import pytest_asyncio

PG_HOST = os.getenv("NEXUM_TEST_PG_HOST", "localhost")
PG_PORT = os.getenv("NEXUM_TEST_PG_PORT", "5432")
OWNER = os.getenv("NEXUM_TEST_OWNER_USER", "nexum")
OWNER_PW = os.getenv("NEXUM_TEST_OWNER_PASSWORD", "nexum")
APP = os.getenv("NEXUM_TEST_APP_USER", "nexum_app")
APP_PW = os.getenv("NEXUM_TEST_APP_PASSWORD", "nexum_app")
DB = f"nexum_test_{os.getpid()}"
REDIS_URL = os.getenv("NEXUM_TEST_REDIS_URL", "redis://localhost:6379/15")

os.environ.update({
    "NEXUM_ENV": "test",
    "NEXUM_DATABASE_URL": f"postgresql+psycopg://{APP}:{APP_PW}@{PG_HOST}:{PG_PORT}/{DB}",
    "NEXUM_MIGRATION_DATABASE_URL": f"postgresql+psycopg://{OWNER}:{OWNER_PW}@{PG_HOST}:{PG_PORT}/{DB}",
    "NEXUM_APP_DB_ROLE": APP,
    "NEXUM_REDIS_URL": REDIS_URL,
    "NEXUM_COOKIE_SECURE": "false",
    "NEXUM_SECRET_KEY": "test-secret-key-0123456789abcdef",
    "NEXUM_LOG_LEVEL": "warning",
    "NEXUM_PUBLIC_URL": "https://nexum.test",
})

TABLES = ["guardrail_events", "guardrail_rules", "prompt_versions",
          "tuning_proposals", "cases", "integrations", "platform_settings", "ai_requests", "ai_runs", "ai_settings",
          "llm_providers",
          "idempotency_keys", "journal_entries", "alarm_entities", "alarms", "ingest_quarantine",
          "connector_errors", "connector_runs", "connector_state", "connectors", "audit_log", "platform_events",
          "sessions", "user_tokens", "user_organizations", "users", "organizations", "tenants"]
PASSWORD = "Correct-Horse-42"
HEADERS = {"X-Nexum-Client": "web"}


def owner_conn(dbname: str = DB) -> psycopg.Connection:
    return psycopg.connect(host=PG_HOST, port=PG_PORT, user=OWNER, password=OWNER_PW, dbname=dbname, autocommit=True)


@pytest.fixture(scope="session", autouse=True)
def database():
    with owner_conn("postgres") as c:
        c.execute(f'DROP DATABASE IF EXISTS "{DB}"')
        c.execute(f'CREATE DATABASE "{DB}"')
    from alembic import command
    from alembic.config import Config

    here = os.path.dirname(os.path.dirname(__file__))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "migrations"))
    command.upgrade(cfg, "head")
    yield
    with owner_conn("postgres") as c:
        c.execute(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)')


@pytest_asyncio.fixture(scope="session", autouse=True)
async def release_connections(database):
    """Close the app's pooled connections before the database is dropped."""
    yield
    from app.core.db import dispose_engine
    from app.core.redis import close_redis

    await dispose_engine()
    await close_redis()


@pytest_asyncio.fixture(autouse=True)
async def clean(release_connections):
    with owner_conn() as c:
        c.execute("SET lock_timeout = '20s'")  # a transaction that a test left open: it fails here, the run does not stop
        c.execute(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE")
    from app.core.redis import get_redis

    await get_redis().flushdb()
    yield


@pytest_asyncio.fixture
async def client():
    import httpx

    from app.main import app

    transport = httpx.ASGITransport(app=app, client=("10.1.2.3", 50000))
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=HEADERS) as c:
        yield c


# --- Helpers -----------------------------------------------------------------

def make_user(email: str, role: str, tenant_id: uuid.UUID | None = None, *, password: str = PASSWORD,
              status: str = "active", mfa_required: bool = True) -> uuid.UUID:
    from app.core.security import hash_password

    uid = uuid.uuid4()
    with owner_conn() as c:
        c.execute(
            "INSERT INTO users (id, tenant_id, email, display_name, role, status, all_organizations, password_hash, "
            "mfa_required, totp_enabled, failed_logins, version) VALUES (%s,%s,%s,%s,%s,%s,false,%s,%s,false,0,1)",
            (uid, tenant_id, email, email.split("@")[0], role, status, hash_password(password), mfa_required))
    return uid


def make_tenant(name: str) -> uuid.UUID:
    tid = uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO tenants (id, name, slug, status, default_language, version) "
                  "VALUES (%s,%s,%s,'active','en',1)", (tid, name, name.lower().replace(" ", "-")))
    return tid


def make_organization(tenant_id: uuid.UUID, name: str) -> uuid.UUID:
    cid = uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO organizations (id, tenant_id, name, code, active, version) VALUES (%s,%s,%s,%s,true,1)",
                  (cid, tenant_id, name, name.upper().replace(" ", "")[:20]))
    return cid


def totp_code(secret: str, offset_steps: int = 0) -> str:
    return pyotp.TOTP(secret).at(time.time() + 30 * offset_steps)


def forget_totp_step(email: str) -> None:
    """Allow the same 30-second code again (tests sign in several times within one step)."""
    with owner_conn() as c:
        c.execute("UPDATE users SET totp_last_step = NULL WHERE lower(email) = lower(%s)", (email,))


class Session:
    """A signed-in browser: keeps the TOTP secret to sign in again."""

    def __init__(self, client, email: str, secret: str):
        self.client, self.email, self.secret = client, email, secret


async def sign_in(client, email: str, password: str = PASSWORD, secret: str | None = None) -> str:
    """Full sign-in (enrolment on first use). Returns the TOTP secret."""
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    body = r.json()
    if body["step"] == "done":
        return secret or ""
    if body["enroll"]:
        secret = body["secret"]
    assert secret, "user already enrolled: pass its secret"
    forget_totp_step(email)
    r = await client.post("/api/v1/auth/mfa", json={"challenge": body["challenge"], "code": totp_code(secret)})
    assert r.status_code == 200, r.text
    return secret


def make_connector(tenant_id: uuid.UUID, organization_id: uuid.UUID, name: str = "BO-PROD", **overrides) -> uuid.UUID:
    """A Sentinel connector with test settings (secrets encrypted like the API does)."""
    import json

    from app.core import crypto

    cid = uuid.uuid4()
    config = {"cloud": "public", "tenant_id": "tid", "client_id": "cid", "subscription_id": "sub",
              "resource_group": "rg", "workspace_name": "ws"}
    values = {"poll_interval_s": 60, "min_severity": "low", "import_closed": False, "initial_lookback_hours": 24,
              "enabled": True, **overrides}
    with owner_conn() as c:
        c.execute(
            "INSERT INTO connectors (id, tenant_id, organization_id, type, name, enabled, config, secrets_enc, "
            "poll_interval_s, min_severity, severity_map, import_closed, initial_lookback_hours, version) "
            "VALUES (%s,%s,%s,'sentinel',%s,%s,%s,%s,%s,%s,%s,%s,%s,1)",
            (cid, tenant_id, organization_id, name, values["enabled"], json.dumps(config),
             crypto.encrypt(json.dumps({"client_secret": "s3cret"})), values["poll_interval_s"],
             values["min_severity"], json.dumps({"High": "high", "Medium": "medium", "Low": "low",
                                                  "Informational": "low"}),
             values["import_closed"], values["initial_lookback_hours"]))
        c.execute("INSERT INTO connector_state (connector_id, tenant_id, health, consecutive_failures) "
                  "VALUES (%s,%s,'unknown',0)", (cid, tenant_id))
    return cid


def make_alarm(tenant_id: uuid.UUID, organization_id: uuid.UUID, connector_id: uuid.UUID, title: str,
               severity: str = "high", external_id: str | None = None, minutes_ago: int = 0) -> uuid.UUID:
    import datetime as dt

    aid = uuid.uuid4()
    created = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=minutes_ago)
    with owner_conn() as c:
        c.execute(
            "INSERT INTO alarms (id, tenant_id, organization_id, connector_id, source_type, external_id, external_ref, "
            "title, severity, source_severity, source_status, mitre_tactics, mitre_techniques, products, state, "
            "source_updated_at, content_hash, version, created_at, updated_at) VALUES "
            "(%s,%s,%s,%s,'sentinel',%s,%s,%s,%s,'High','New','{}','{}','{}','new',%s,'h',1,%s,%s)",
            (aid, tenant_id, organization_id, connector_id, external_id or str(aid), f"#{str(aid)[:4]}", title, severity,
             created, created, created))
    return aid


def case_as_lead(case_id) -> None:
    """The case with the owner, the state and the investigations a test wrote on its main alarm, as if they had been set
    through the service."""
    with owner_conn() as c:
        c.execute("UPDATE cases c SET owner_id = a.owner_id, state = a.state, outcome = a.outcome FROM alarms a "
                  "WHERE a.id = c.main_alarm_id AND c.id = %s", (case_id,))
        c.execute("UPDATE ai_runs r SET case_id = c.id FROM cases c WHERE r.alarm_id = c.main_alarm_id AND c.id = %s "
                  "AND r.trigger <> 'case'", (case_id,))
