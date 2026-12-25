"""Security fixes (block A): secrets only to the address they were saved with, outbound destinations, KQL and SPL
read-only guards, organization scope of integrations, and series of duplicates within one organization."""

import httpx
import pytest
from connectors.sentinel import kql_tables
from connectors.splunk import spl

from app.ai import providers
from app.ai.settings import resolve_rows
from app.api.routes import ai as ai_routes
from app.connectors.base import InvalidQuery
from app.core import crypto, outbound
from app.integrations import http as guard
from app.models import AiSettings, LlmProvider
from tests.conftest import owner_conn, sign_in
from tests.test_alarms import world


def _row(level: str, url: str | None, key: str | None = None) -> AiSettings:
    return AiSettings(level=level, data={"mentis": {"url": url, "answer_minutes": 10, "max_consultations": 5}},
                      mentis_key_enc=crypto.encrypt(key) if key else None)


def test_mentis_is_each_tenants_own_connection():
    # A platform Mentis (stored before 0.9) is never inherited: a tenant without its own has no Mentis.
    platform = _row("platform", "https://mentis.mssp.example", "platform-key")
    none = resolve_rows(platform, None, None)
    assert none.values["mentis"]["url"] is None and none.mentis_key is None and none.mode == "llm"
    same = resolve_rows(platform, _row("tenant", "https://mentis.mssp.example"), None)
    assert same.mentis_key is None  # the same address without the tenant's own key: no key
    own = resolve_rows(platform, _row("tenant", "https://mentis.tenant.example", "tenant-key"), None)
    assert own.mentis_key == "tenant-key" and own.mentis_key_source == "tenant"


async def test_the_mentis_test_never_sends_the_stored_key_to_a_typed_address(client, monkeypatch):
    from tests.test_ai import world as ai_world
    ai_world()
    sent: list[tuple[str, str | None]] = []

    async def fake_me(url, key, transport=None):
        sent.append((url, key))
        return {}

    monkeypatch.setattr(ai_routes.mentis, "me", fake_me)
    await sign_in(client, "admin@acme.test")
    t = (await client.get("/api/v1/ai/settings")).json()
    t = (await client.patch("/api/v1/ai/settings", json={"version": t["version"], "mentis_key": "tenant-key",
                                                          "sections": {"mentis": {"url": "https://mentis.test"}}})).json()
    assert (await client.post("/api/v1/ai/mentis/test", json={})).json()["ok"]
    assert (await client.post("/api/v1/ai/mentis/test", json={"url": "https://attacker.example"})).json()["ok"]
    assert sent == [("https://mentis.test", "tenant-key"), ("https://attacker.example", None)]
    # A new address saved without the key: refused (the stored key belongs to the old address).
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "mentis": {"url": "https://attacker.example"}}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "mentis_key_required"


async def test_a_provider_key_goes_only_to_its_own_endpoint(client):
    from tests.test_ai import world as ai_world
    ai_world()
    await sign_in(client, "admin@acme.test")
    r = await client.post("/api/v1/ai/providers", json={"name": "OpenAI", "kind": "openai", "model": "gpt-4.1",
                                                       "api_key": "sk-secret-0123456789"})
    assert r.status_code == 201, r.text
    p = r.json()
    moved = await client.patch(f"/api/v1/ai/providers/{p['id']}", json={
        **{k: p[k] for k in ("name", "model", "api_version", "context_window", "enabled", "version")},
        "endpoint": "https://attacker.example/v1"})
    assert moved.status_code == 422 and moved.json()["error"]["code"] == "provider_key_required"
    stored = LlmProvider(kind="openai", endpoint=None, api_key_enc=crypto.encrypt("sk-secret-0123456789"))
    assert providers.stored_key_for(stored, "openai", None) == "sk-secret-0123456789"
    assert providers.stored_key_for(stored, "openai", "https://attacker.example/v1") is None
    assert providers.stored_key_for(stored, "anthropic", None) is None


async def test_outbound_requests_never_reach_metadata_loopback_or_internal_services():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": []})

    guard.set_resolver(lambda host: {"llm.example": ["203.0.113.10"], "meta.example": ["169.254.169.254"],
                                     "lan.example": ["10.1.2.3"]}.get(host, []))
    try:
        t = outbound.GuardedTransport(httpx.MockTransport(handler))
        async with httpx.AsyncClient(transport=t) as c:
            for url in ("http://169.254.169.254/latest/meta-data", "http://127.0.0.1:8000/health",
                        "https://meta.example/x", "https://nowhere.example/x"):
                with pytest.raises(outbound.DestinationRefused):
                    await c.get(url)
            assert (await c.get("https://llm.example/v1/models")).status_code == 200
            assert (await c.get("http://lan.example:11434/v1/models")).status_code == 200  # self-hosted model
    finally:
        guard.set_resolver(None)
    assert seen[0].url.host == "203.0.113.10" and seen[0].headers["host"] == "llm.example"
    assert seen[0].extensions["sni_hostname"] == "llm.example"


def test_kql_guard_reads_strings_and_subqueries_as_kql_does():
    for bad in ('SecurityEvent | where Account != "//" | union workspace("other-customer").SecurityEvent',
                "union *", "union withsource=T *", "SigninLogs | union Sign*", 'SigninLogs | where a == "x'):
        with pytest.raises(InvalidQuery):
            kql_tables(bad)
    assert kql_tables('SigninLogs | where UserPrincipalName == "a//b" | take 1') == ["SigninLogs"]
    assert kql_tables("SecurityEvent | where Account in ((SigninLogs | project UserPrincipalName))") == [
        "SecurityEvent", "SigninLogs"]
    assert kql_tables("SecurityEvent | extend n = toscalar(SigninLogs | count)") == ["SecurityEvent", "SigninLogs"]
    assert kql_tables("SecurityEvent | join hint.strategy=broadcast (SigninLogs) on X") == ["SecurityEvent",
                                                                                          "SigninLogs"]
    assert kql_tables("SigninLogs | extend u = tolower(UserPrincipalName) | project a, b") == ["SigninLogs"]


def test_spl_macros_are_refused():
    with pytest.raises(InvalidQuery, match="Macros"):
        spl.indexes("index=edr_logon `notable` | head 5")


async def test_integrations_follow_the_organization_scope(client):
    w = world()  # ana sees Banca Orizzonte only
    await sign_in(client, "ana@acme.test")
    assert (await client.get(f"/api/v1/organizations/{w['bo']}/integrations")).status_code == 200
    r = await client.get(f"/api/v1/organizations/{w['en']}/integrations")
    assert r.status_code == 404 and r.json()["error"]["code"] == "organization_not_found"


async def test_a_series_stays_within_one_organization_and_one_level(client):
    w = world()
    await sign_in(client, "lead@acme.test")  # sees every organization

    async def close(alarm, original):
        a = (await client.post(f"/api/v1/alarms/{alarm}/take")).json()
        return await client.post(f"/api/v1/alarms/{alarm}/close", json={
            "version": a["version"], "outcome": "duplicate", "note": "Same", "duplicate_of": str(original)})

    r = await close(w["a3"], w["a1"])  # Energia Nord's alarm as a duplicate of Banca Orizzonte's
    assert r.status_code == 422 and r.json()["error"]["code"] == "duplicate_other_organization"
    assert (await close(w["a2"], w["a1"])).status_code == 200
    r = await close(w["a1"], w["a2"])  # a1 is the original of a2: it cannot itself become a duplicate
    assert r.status_code == 422 and r.json()["error"]["code"] in ("alarm_has_occurrences", "duplicate_of_occurrence")


def test_internal_services_are_named_by_their_own_aliases():
    """The guard names Nexum's services by aliases no other product uses: a plain name such as "web" can resolve
    to Mentis's container on a network Nexum shares with it, which must stay reachable."""
    from pathlib import Path

    import yaml

    compose = yaml.safe_load((Path(__file__).resolve().parents[2] / "docker-compose.yml").read_text())
    aliases = set()
    for svc in compose["services"].values():
        nets = svc.get("networks") or {}
        for conf in (nets.values() if isinstance(nets, dict) else []):
            aliases.update((conf or {}).get("aliases") or [])
    names = set(guard.INTERNAL_NAMES) - {"localhost"}
    assert names <= aliases and all(n.startswith("nexum-") for n in names)
    assert {"nexum-api", "nexum-postgres", "nexum-redis", "nexum-worker", "nexum-scheduler", "nexum-web"} <= names


async def test_the_audit_export_holds_no_formula(client):
    """A spreadsheet runs a cell that starts with one of = + - @: an organization's name or an alarm's title is a text."""
    import csv
    import io

    w = world()
    with owner_conn() as c:
        c.execute("UPDATE users SET role = 'tenant_admin' WHERE email = 'lead@acme.test'")
    await sign_in(client, "lead@acme.test")
    names = ['=HYPERLINK("http://x.example","y")', "+1", "-1", "@SUM(A1)", "\t=1", "Plain = name"]
    for i, name in enumerate(names):
        r = await client.post("/api/v1/organizations", json={"name": name, "code": f"C{i}"})
        assert r.status_code == 201, r.text
    r = await client.get("/api/v1/audit/export.csv", params={"action": "organization.created"})
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == len(names) and w["tid"]
    assert not [x for row in rows for x in row.values() if x[:1] in "=+-@\t\r" and x]
    assert "Plain = name" in {x["target"] for x in rows} and "'+1" in {x["target"] for x in rows}


def test_a_clouds_metadata_service_is_refused_whatever_its_address():
    """Not all of them are link-local: AWS over IPv6, Alibaba Cloud and Azure's host have addresses of other ranges."""
    for ip in ("169.254.169.254", "::ffff:169.254.169.254", "fe80::a9fe:a9fe", "64:ff9b::a9fe:a9fe",
               "fd00:ec2::254", "100.100.100.200", "168.63.129.16"):
        assert guard.destination_problem(ip, True), ip
    assert guard.destination_problem("fd00:1::5", True) is None and guard.destination_problem("100.100.1.1", True) is None
