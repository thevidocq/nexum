"""The guardrails page: one value at a time inherited, changed and restored, who differs, what intervened, and a
catalogue that never falls behind the settings or the UI's texts (docs/DESIGN.md, *Guardrails*)."""

import asyncio
import json
from pathlib import Path

import pytest

from app.ai.settings import DEFAULTS, ON_GUARDRAILS
from app.guardrails import catalog
from app.guardrails import events as guardrail_events
from app.investigation import verdict_check
from tests.conftest import make_alarm, make_organization, make_tenant, owner_conn, sign_in
from tests.test_ai import world
from tests.test_investigation import _fake_agent, simulated  # noqa: F401  (fixture)
from tests.test_source_updates import _investigate, _setup, _verdict_model
from tests.test_verdict_check import ALARM, STEPS

I18N = Path(__file__).parents[2] / "frontend" / "src" / "i18n"


def _item(view: dict, key: str) -> dict:
    return next(i for i in view["items"] if i["key"] == key)


async def _get(client, url: str) -> dict:
    r = await client.get(url)
    assert r.status_code == 200, r.text
    return r.json()


async def _set(client, url: str, key: str, **body) -> dict:
    version = (await _get(client, url))["version"]
    r = await client.patch(f"{url}/{key}", json={"version": version, **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_every_guardrail_has_a_setting_and_its_texts():
    texts = {lang: json.loads((I18N / f"{lang}.json").read_text())["guardrails"] for lang in ("it", "en")}
    for g in catalog.CATALOG:
        assert g.group in catalog.GROUPS
        for lang, t in texts.items():
            assert t["name"].get(g.key) and t["hint"].get(g.key), (lang, g.key)
            assert all(t["option"].get(o) for o in g.options) and (not g.unit or f"{g.unit}_other" in t["unit"]), (lang, g.key)
        if g.kind != catalog.FIXED:
            assert g.field in DEFAULTS[g.section] and (not g.switch or g.switch in DEFAULTS[g.section])
    assert len(catalog.BY_KEY) == len(catalog.CATALOG)
    # Every value of these sections is on the page: a new one without its entry would be a hidden control.
    shown = {(g.section, f) for g in catalog.CATALOG for f in (g.field, g.switch) if f}
    for section in ("guardrails", "queries", "approval", "data", "limits"):
        assert {(section, f) for f in DEFAULTS[section]} <= shown, section
    assert {("correlation", f) for f in ON_GUARDRAILS["correlation"]} <= shown


async def test_one_value_is_changed_alone_and_restored(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    tenant, org = "/api/v1/guardrails", f"/api/v1/organizations/{w['bo']}/guardrails"
    before = await _get(client, org)
    assert _item(before, "min_confidence")["value"] == 50 and not _item(before, "min_confidence")["custom"]
    view = await _set(client, org, "min_confidence", value=70)
    mine = _item(view, "min_confidence")
    assert (mine["value"], mine["default_value"], mine["custom"], mine["active"]) == (70, 50, True, True)
    # The other values of the same section still follow the tenant.
    await _set(client, tenant, "max_turns", value=60)
    view = await _get(client, org)
    assert _item(view, "max_turns")["value"] == 60 and not _item(view, "max_turns")["custom"]
    # The tenant's page says who differs and how, and counts no interventions.
    row = _item(await _get(client, tenant), "min_confidence")
    assert [(d["id"], d["value"]) for d in row["differing"]] == [(str(w["bo"]), 70)] and row["hits"] is None
    detail = await _get(client, f"{org}/min_confidence")
    assert (detail["changes"][0]["before"]["value"], detail["changes"][0]["after"]["value"]) == (50, 70)
    view = await _set(client, org, "min_confidence", reset=True)
    assert _item(view, "min_confidence")["value"] == 50 and not _item(view, "min_confidence")["custom"]
    assert view["last_change"]["by"]


async def test_switches_and_values_out_of_range(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    url = f"/api/v1/organizations/{w['bo']}/guardrails"
    assert not _item(await _set(client, url, "invented_values", active=False), "invented_values")["active"]
    # A threshold with its switch keeps its value when it is turned off.
    off = _item(await _set(client, url, "min_confidence", active=False, value=60), "min_confidence")
    assert (off["active"], off["value"]) == (False, 60)
    version = (await _get(client, url))["version"]
    for key, body, code in (("min_confidence", {"value": 0}, "guardrail_value"),
                            ("read_only", {"active": False}, "guardrail_fixed"),
                            ("nope", {"value": 1}, "guardrail_not_found"),
                            ("close_duplicates", {"value": "x"}, "invalid_ai_setting")):
        r = await client.patch(f"{url}/{key}", json={"version": version, **body})
        assert r.status_code >= 400 and r.json()["error"]["code"] == code, r.text
    r = await client.patch(f"{url}/max_turns", json={"version": version - 1, "value": 20})
    assert r.status_code == 409


async def test_the_ai_page_keeps_the_values_of_the_guardrails(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    url, ai = f"/api/v1/organizations/{w['bo']}/guardrails", f"/api/v1/organizations/{w['bo']}/ai"
    await _set(client, url, "max_alarms", value=30)
    view = await _get(client, ai)
    assert "correlation" not in view["own"]  # the section still reads as inherited there
    # The page sends the section whole, with the values it does not show: they are not taken from it.
    for section in ({**view["effective"]["correlation"], "idle_hours": 10, "max_alarms": 99}, None):
        r = await client.patch(ai, json={"version": view["version"], "sections": {"correlation": section}})
        assert r.status_code == 200, r.text
        view = r.json()
        assert view["effective"]["correlation"]["max_alarms"] == 30
        with owner_conn() as c:  # the audit log names the organization
            [named] = c.execute("SELECT target_label FROM audit_log WHERE action = 'ai.settings.updated' "
                                "ORDER BY id DESC").fetchone()
            assert [named] == list(c.execute("SELECT name FROM organizations WHERE id = %s", (w["bo"],)).fetchone())
        hub = _item(await _set(client, "/api/v1/guardrails", "hub_threshold", value=20 if section else 25), "hub_threshold")
        mine = _item(await _get(client, url), "hub_threshold")
        assert mine["value"] == hub["value"] and not mine["custom"]  # still inherited
    assert view["effective"]["correlation"]["idle_hours"] == DEFAULTS["correlation"]["idle_hours"]


async def test_another_tenants_organization_is_not_reachable(client):
    world()
    other = make_organization(make_tenant("Other MSSP"), "Elsewhere")
    await sign_in(client, "admin@acme.test")
    for url in (f"/api/v1/organizations/{other}/guardrails", f"/api/v1/organizations/{other}/guardrails/min_confidence"):
        assert (await client.get(url)).status_code == 404


async def test_interventions_are_recorded_on_the_alarm(client, simulated):  # noqa: F811
    w = await _setup(client)
    url = f"/api/v1/organizations/{w['bo']}/guardrails"
    await _set(client, url, "min_confidence", value=95)
    run = await _investigate(client, w, _verdict_model("false_positive", 0.9))
    assert run["result"]["verdict"]["needs_analyst"] is True
    row = _item(await _get(client, url), "min_confidence")
    assert row["hits"] == 1 and row["trend"][-1] == 1
    recent = (await _get(client, f"{url}/min_confidence"))["recent"]
    assert [(r["alarm_id"], r["detail"]) for r in recent] == [(str(w["alarm"]), "90%")]


@pytest.mark.parametrize(("choice", "closed", "sent"), [("source", True, True), ("nexum", True, False), ("off", False, False)])
async def test_duplicates_close_as_the_guardrail_says(client, simulated, choice, closed, sent):  # noqa: F811
    w = await _setup(client)
    dup = make_alarm(w["tid"], w["bo"], w["k"], "Sign-in of a.ferri again")
    with owner_conn() as c:
        c.execute("UPDATE alarms SET duplicate_of = %s WHERE id = %s", (w["alarm"], dup))
    url = f"/api/v1/organizations/{w['bo']}/guardrails"
    await _set(client, url, "close_duplicates", value=choice)
    await _set(client, url, "close_on_approval", value="off")  # an original that is closed takes them with it
    run = await _investigate(client, w, _verdict_model("benign", 0.9))
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run['id']}/approve", json={"version": run["version"]})
    assert r.status_code == 204, r.text
    with owner_conn() as c:
        assert (c.execute("SELECT state FROM alarms WHERE id = %s", (dup,)).fetchone()[0] == "closed") is closed
        assert (c.execute("SELECT count(*) FROM outbox WHERE alarm_id = %s", (dup,)).fetchone()[0] == 1) is sent
    assert _item(await _get(client, url), "close_duplicates")["hits"] == int(closed)


async def test_a_held_query_is_counted_on_its_limit(client, simulated):  # noqa: F811
    w = await _setup(client)
    url = f"/api/v1/organizations/{w['bo']}/guardrails"
    await _investigate(client, w, _fake_agent)  # its second query reads years, its verdict confirms events without data
    view = await _get(client, url)
    assert _item(view, "max_window_hours")["hits"] == 1 and _item(view, "unproven_events")["hits"] == 1
    assert (await _get(client, f"{url}/max_window_hours"))["recent"][0]["detail"] == "SigninLogs"


def test_a_rule_turned_off_flags_nothing():
    verdict = {"analysis": "Traffic to 203.0.113.99.", "evidence": [{"finding": "x", "steps": []}]}
    codes = {i["code"] for i in verdict_check.rules(verdict, ALARM, STEPS)}
    assert {"unknown_value", "evidence_without_step"} <= codes
    on = dict.fromkeys(verdict_check.GUARDRAIL.values(), True) | {"invented_values": False}
    assert {i["code"] for i in verdict_check.rules(verdict, ALARM, STEPS, on)} == codes - {"unknown_value"}


async def test_old_interventions_are_purged(client):
    from app.core.db import session_scope

    w = world()
    with owner_conn() as c:
        for days in (1, 200):
            c.execute("INSERT INTO guardrail_events (id, tenant_id, organization_id, alarm_id, guardrail, created_at) "
                      "SELECT gen_random_uuid(), %s, %s, id, 'read_only', now() - make_interval(days => %s) FROM alarms LIMIT 1",
                      (w["tid"], w["bo"], days))
    async with session_scope("platform") as db:
        assert await guardrail_events.purge(db) == 1


def test_an_uncounted_guardrail_cannot_be_recorded():
    with pytest.raises(ValueError):
        guardrail_events.record(None, "max_rows", tenant_id=None, organization_id=None, alarm_id=None)  # type: ignore[arg-type]


async def test_a_platform_change_is_audited_with_its_values(client):
    world()
    await sign_in(client, "root@nexum.test")
    url = "/api/v1/platform/guardrails"
    await _set(client, url, "min_confidence", value=70)
    [change] = (await _get(client, f"{url}/min_confidence"))["changes"]
    assert (change["before"]["value"], change["after"]["value"]) == (50, 70)
    # Above the platform's own maximum: refused, not quietly lowered.
    view = await _get(client, url)
    r = await client.patch(f"{url}/analyses_per_hour", json={"version": view["version"], "value": 100_000})
    assert r.status_code == 422, r.text


async def test_two_first_changes_at_once(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    url = f"/api/v1/organizations/{w['bo']}/guardrails/max_turns"
    answers = await asyncio.gather(*(client.patch(url, json={"version": 0, "value": 20}) for _ in range(4)))
    codes = [r.status_code for r in answers]
    assert sorted(codes) == [200, 409, 409, 409]


async def test_an_event_ahead_of_the_clock(client):
    w = world()
    with owner_conn() as c:
        c.execute("INSERT INTO guardrail_events (id, tenant_id, organization_id, alarm_id, guardrail, created_at) "
                  "SELECT gen_random_uuid(), %s, %s, id, 'read_only', now() + interval '5 seconds' FROM alarms LIMIT 1",
                  (w["tid"], w["bo"]))
    await sign_in(client, "admin@acme.test")
    assert _item(await _get(client, f"/api/v1/organizations/{w['bo']}/guardrails"), "read_only")["trend"][-1] == 1


async def test_the_platforms_rules_are_not_changes_of_a_level(client):
    """A default lowered by the platform's maximum is the default, and a tenant's value brought back to it does not differ."""
    world()
    await sign_in(client, "admin@acme.test")
    await _set(client, "/api/v1/guardrails", "raw_logs", active=False)
    await _set(client, "/api/v1/guardrails", "analyses_per_hour", value=100)
    await sign_in(client, "root@nexum.test")
    url = "/api/v1/platform/guardrails"
    assert len(_item(await _get(client, url), "raw_logs")["differing"]) == 1
    ai = await _get(client, "/api/v1/platform/ai")
    enforced = {**ai["effective"]["enforced"], "no_raw_logs": True, "max_analyses_per_hour": 20, "max_tokens_per_day": 1000}
    r = await client.patch("/api/v1/platform/ai", json={"version": ai["version"], "sections": {"enforced": enforced}})
    assert r.status_code == 200, r.text
    view = await _get(client, url)
    for key, value in (("raw_logs", None), ("analyses_per_hour", 20), ("tokens_per_day", 1000)):
        item = _item(view, key)
        assert (item["value"], item["default_value"], item["custom"], item["differing"]) == (value, value, False, []), key
