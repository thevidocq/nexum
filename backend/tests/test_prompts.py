"""Prompts as data: versions per platform and tenant, checks on a text, what a run gets."""
import json
import re
import uuid
from pathlib import Path

import psycopg
import pytest
import yaml

from app.ai import engine
from app.ai.prompts import ORIGINAL, template, tool_text
from app.ai.prompts.catalog import CATALOG
from app.ai.prompts.service import EXAMPLES, check, preview
from app.core.errors import Invalid
from app.investigation import schema as source_schema
from app.investigation.tools import TOOLS, with_chain
from tests.conftest import APP, APP_PW, DB, PG_HOST, PG_PORT, make_tenant, make_user, sign_in
from tests.test_investigation import Fakes, simulated  # noqa: F401  (fixture)
from tests.test_investigation_stages import Model, _setup

URL = "/api/v1/ai/prompts"
GUIDE = "guidance.other"
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("key", list(CATALOG))
def test_every_original_is_a_valid_text(key):
    p = CATALOG[key]
    assert check(p, p.original) == p.original
    text = preview(key, p.original)
    assert "[[" not in text and not [v for v in p.variables if "{" + v + "}" in text]
    assert set(p.variables) <= set(EXAMPLES)
    if p.locked:
        assert text.endswith(p.locked)


def test_a_template_is_filled_in_one_pass():
    text = "[[if a]]A {x}[[end]]\n\n[[if not a]]B[[end]]\n\nC {other}"
    assert template.render(text, {"x": "{y}", "y": "no"}, {"a"}) == "A {y}\n\nC {other}"
    assert template.render(text, {}, ()) == "B\n\nC {other}"


@pytest.mark.parametrize(("key", "text", "code"), [
    ("classification", "Hello {organisation}", "prompt_unknown_variable"),
    ("follow_up", "Go on.", "prompt_missing_variable"),
    ("classification", "[[if knowledge]] open", "prompt_invalid_condition"),
    ("classification", "[[if other]]x[[end]]", "prompt_invalid_condition"),
    ("investigation", "[[if mentis]]a[[if integrations]]b[[end]]c[[end]]", "prompt_invalid_condition"),
    ("tool.report_check", "[tool]\nReport.\n\n[nothing]\nx", "prompt_unknown_field"),
    ("tool.report_check", "Report.", "prompt_tool_section"),
    ("classification", "   ", "invalid_prompt_text"),
])
def test_a_text_that_would_not_work_is_refused(key, text, code):
    with pytest.raises(Invalid) as e:
        check(CATALOG[key], text)
    assert e.value.code == code


def test_a_tool_keeps_its_structure_whatever_its_text():
    tool = tool_text.describe(TOOLS["propose_verdict"], {"tool": "Conclude.", "events.title": "What.", "gone": "x"})
    props = tool["parameters"]["properties"]
    assert tool["description"] == "Conclude." and props["events"]["items"]["properties"]["title"]["description"] == "What."
    assert "description" not in props["summary"]
    assert "description" not in TOOLS["propose_verdict"]["parameters"]["properties"]["events"]
    assert props["outcome"]["enum"] and "chain" not in with_chain(tool, False)["parameters"]["properties"]
    assert "chain" in with_chain(tool, True)["parameters"]["required"]
    assert ORIGINAL.tool(TOOLS["query_source"], {"source": "S", "query_language": "KQL"})["description"].count("KQL") == 1


def test_the_agent_is_told_how_a_query_of_its_source_begins():
    """Splunk's indexes were used as Sentinel's tables (`network | search …`) and the first queries refused."""
    from app.connectors import registry
    for kind, start in (("sentinel", "<table> |"), ("splunk", "index="), ("secops", "metadata.event_type =")):
        caps = registry.get(kind).capabilities
        tool = ORIGINAL.tool(TOOLS["query_source"], {"source": "S", "query_language": caps.query_language,
                                                     "query_example": caps.query_example})
        assert f"written like this: {start}" in tool["parameters"]["properties"]["query"]["description"]


async def _tenant_admin(client):
    tid = make_tenant("Prompt SOC")
    make_user("admin@prompt.test", "tenant_admin", tid)
    make_user("ana@prompt.test", "analyst", tid)
    await sign_in(client, "admin@prompt.test")
    return tid


def test_a_legitimate_cause_is_looked_for_before_a_malicious_outcome():
    agent, checker = CATALOG["investigation"].original, CATALOG["verdict_check"].original
    assert "both as the one that acts and as the one acted upon" in agent
    assert "whether a change recorded shortly before" in agent
    assert "no step searched whether a change" in checker
    verdict = CATALOG["tool.propose_verdict"].original
    assert "when a legitimate cause was looked for and the logs show none that explains them" in verdict
    assert 'an attack is "confirmed" only when the logs leave no other reasonable explanation' in verdict


@pytest.mark.parametrize("key", list(CATALOG))
def test_a_prompt_never_refers_to_a_given_alarm_or_case(key):
    """Rules that hold for any alarm: no address, account, host, domain or number of an investigation in a text."""
    text = CATALOG[key].original
    found = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[\w.]+@[\w-]+\.\w+|\bCASE-\d+|#\d{3,}|\b(?:svc|adm)[_.]\w+"
                       r"|\b[A-Z]{2,4}-(?:WS|FS|DC|LAP|SRV|MGT|SCAN)-?\d+", text)
    assert not found
    simulated_names = {str(o["name"]) for f in (ROOT / "simulator/scenarios").glob("*.yaml")
                       for o in (yaml.safe_load(f.read_text()) or {}).get("organizations") or [] if isinstance(o, dict)}
    assert not [n for n in simulated_names if n in text]


@pytest.mark.parametrize("key", [k for k in CATALOG if k.startswith("guidance.")])
def test_a_guidance_has_both_sides(key):
    text = CATALOG[key].original
    attack, normal = text.index("Signs of an attack:"), text.index("Signs of a normal activity:")
    assert text.index("What to verify:") < attack < normal
    assert "shortly before" in text[:attack] or "under way" in text[:attack] or "took place" in text[:attack] \
        or "Earlier messages" in text[:attack]


def test_the_classification_is_told_what_can_answer_its_questions():
    values = {"organization": "o", "language": "English", "tables": "SigninLogs", "integrations": "VirusTotal (threat_intel)"}
    text = CATALOG["classification"].original
    alone = template.render(text, values, {"tables_known"})
    assert "no reputation service" in alone and "VirusTotal" not in alone
    joined = template.render(text, values, {"tables_known", "integrations"})
    assert "VirusTotal (threat_intel)" in joined and "no reputation service" not in joined


async def test_versions_of_a_tenant(client):
    await _tenant_admin(client)
    items = {p["key"]: p for p in (await client.get(URL)).json()}
    assert list(items) == list(CATALOG) and items[GUIDE]["source"] == "original" and items[GUIDE]["version"] is None
    one = (await client.get(f"{URL}/{GUIDE}")).json()
    assert one["text"] == CATALOG[GUIDE].original and one["versions"] == [] and one["revision"] == "0.0"

    async def save(text, revision, note=None):
        return await client.post(f"{URL}/{GUIDE}/versions", json={"text": text, "revision": revision, "note": note})

    assert (await save(one["text"], "0.0")).json()["error"]["code"] == "prompt_unchanged"
    v1 = await save("- First", "0.0", "Start")
    assert v1.status_code == 201 and v1.json()["active"] == 1 and v1.json()["versions"][0]["note"] == "Start"
    stale = await save("- Second", "0.0")  # made on what someone else has since changed
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"
    v2 = (await save("- Second", v1.json()["revision"])).json()
    assert [(v["number"], v["active"]) for v in v2["versions"]] == [(2, True), (1, False)]

    async def activate(number, revision):
        return (await client.post(f"{URL}/{GUIDE}/activate", json={"number": number, "revision": revision})).json()

    back = await activate(1, v2["revision"])
    assert back["text"] == "- First" and back["active"] == 1 and len(back["versions"]) == 2
    original = await activate(None, back["revision"])
    assert original["active"] is None and original["text"] == CATALOG[GUIDE].original
    assert (await save("- Third", original["revision"])).json()["active"] == 3  # numbers are never used again
    audit = (await client.get("/api/v1/audit")).text
    assert "ai.prompt.saved" in audit and "ai.prompt.activated" in audit
    assert (await client.get(f"{URL}/unknown")).status_code == 404


async def test_only_administrators_and_only_their_own(client):
    await _tenant_admin(client)
    await client.post(f"{URL}/{GUIDE}/versions", json={"text": "- Mine", "revision": "0.0"})
    assert (await client.get(f"/api/v1/platform/ai/prompts/{GUIDE}")).status_code == 403
    await sign_in(client, "ana@prompt.test")
    assert (await client.get(URL)).status_code == 403
    other = make_tenant("Other SOC")
    make_user("admin@other.test", "tenant_admin", other)
    await sign_in(client, "admin@other.test")
    assert (await client.get(f"{URL}/{GUIDE}")).json()["versions"] == []


async def test_a_tenant_follows_the_platform_until_it_customizes(client):
    tid = await _tenant_admin(client)
    make_user("root@prompt.test", "super_admin")
    await sign_in(client, "root@prompt.test")
    platform = "/api/v1/platform/ai/prompts"
    p1 = (await client.post(f"{platform}/{GUIDE}/versions", json={"text": "- Platform 1", "revision": "0.0"})).json()
    assert p1["active"] == 1
    from app.ai import prompts
    from app.core.db import session_scope

    async def in_force():
        async with session_scope("tenant", tid) as db:
            return await prompts.load(db, tid)

    used = await in_force()
    assert used.text(GUIDE) == "- Platform 1"
    assert used.record()["custom"] == [{"key": GUIDE, "level": "platform", "version": 1}]

    client.cookies.clear()
    from tests.conftest import owner_conn
    with owner_conn() as c:
        c.execute("UPDATE users SET totp_enabled = false, totp_secret_enc = NULL")
    await sign_in(client, "admin@prompt.test")
    mine = (await client.get(f"{URL}/{GUIDE}")).json()
    assert mine["base"] == {"level": "platform", "text": "- Platform 1", "version": 1}
    mine = (await client.post(f"{URL}/{GUIDE}/versions", json={"text": "- Tenant", "revision": "0.0"})).json()
    assert mine["base_changed"] is False and (await in_force()).record()["custom"][0]["level"] == "tenant"

    with owner_conn() as c:
        c.execute("UPDATE users SET totp_enabled = false, totp_secret_enc = NULL")
    client.cookies.clear()
    await sign_in(client, "root@prompt.test")
    await client.post(f"{platform}/{GUIDE}/versions", json={"text": "- Platform 2", "revision": p1["revision"]})
    with owner_conn() as c:
        c.execute("UPDATE users SET totp_enabled = false, totp_secret_enc = NULL")
    client.cookies.clear()
    await sign_in(client, "admin@prompt.test")
    after = (await client.get(f"{URL}/{GUIDE}")).json()
    assert after["text"] == "- Tenant" and after["base_changed"] is True  # its own text stays; the page says it


async def test_a_version_cannot_be_rewritten_by_the_application(client):
    await _tenant_admin(client)
    await client.post(f"{URL}/{GUIDE}/versions", json={"text": "- Mine", "revision": "0.0"})
    for sql in ("UPDATE prompt_versions SET text = 'x'", "DELETE FROM prompt_versions"):
        with psycopg.connect(host=PG_HOST, port=PG_PORT, user=APP, password=APP_PW, dbname=DB) as c, \
                pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT set_config('app.scope', 'platform', false)")
            c.execute(sql)


async def test_an_investigation_uses_and_records_the_customized_prompts(client, simulated):  # noqa: F811
    w = await _setup(client)
    for key, text in (("investigation", "Agent of {organization}. Tools: {tools}."),
                      ("guidance.identity_access", "- Look at the MFA."),
                      ("tool.propose_verdict", "[tool]\nGive the verdict our way.")):
        r = await client.post(f"{URL}/{key}/versions", json={"text": text, "revision": "0.0"})
        assert r.status_code == 201, r.text
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    fakes = Model()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=fakes) == "succeeded"
    screening = fakes.sent[1]
    system = screening["messages"][0]["content"]
    assert system.startswith("Agent of ") and system.endswith(CATALOG["investigation"].locked)
    assert "- Look at the MFA." in screening["messages"][-1]["content"]
    verdict = next(t["function"] for t in screening["tools"] if t["function"]["name"] == "propose_verdict")
    assert verdict["description"] == "Give the verdict our way."
    run = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    assert [(p["key"], p["level"], p["version"]) for p in run["prompts"]["custom"]] == [
        ("guidance.identity_access", "tenant", 1), ("investigation", "tenant", 1), ("tool.propose_verdict", "tenant", 1)]


def test_the_preview_of_a_tool_is_what_the_model_receives():
    tool = json.loads(preview("tool.query_source", "[tool]\nQuery {source}.\n\n[query]\nOne query."))
    assert tool["description"] == "Query EXAMPLE-SENTINEL (sentinel)."
    assert tool["parameters"]["properties"]["query"]["description"] == "One query."


class Classified(Model):
    """Keeps what the classification is told."""

    def __init__(self):
        super().__init__()
        self.told: list[str] = []

    async def handle_async_request(self, request):
        if request.url.host == "llm.local":
            body = json.loads(request.content)
            if [t["function"]["name"] for t in body.get("tools") or []] == ["classify_alarm"]:
                self.told.append(body["messages"][0]["content"])
        return await super().handle_async_request(request)


async def test_the_classification_knows_the_tables_its_questions_can_use(client, simulated):  # noqa: F811
    w = await _setup(client)
    assert await source_schema.refresh(w["k"], transport=Fakes().sim) == "ok"
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    model = Classified()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    assert model.told and all("SigninLogs" in x and "Syslog" not in x and "[[" not in x for x in model.told)
