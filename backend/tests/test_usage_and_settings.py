"""The usage limits by level, what waits for them, and settings that did not do what their page says."""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai import engine, runs, turns
from app.ai import settings as ai_settings
from app.ai.providers import ProviderAccess
from app.ai.usage import exceeded
from app.core.db import session_scope
from app.guardrails.catalog import CATALOG
from app.models import AiRun
from app.tuning import service as tuning
from tests.conftest import make_alarm, make_organization, owner_conn, sign_in
from tests.test_ai import _provider, world

NOW = datetime.now(UTC)


def _settings(level: str, tid, org, data: dict) -> None:
    with owner_conn() as c:
        c.execute("INSERT INTO ai_settings (id, level, tenant_id, organization_id, data, version) VALUES (%s,%s,%s,%s,%s,1)",
                  (uuid.uuid4(), level, tid, org, json.dumps(data)))
        c.commit()


def _ran(w, org, minutes_ago: int, n: int = 1) -> None:
    for _ in range(n):
        alarm, run = make_alarm(w["tid"], org, w["k"], "Past"), uuid.uuid4()
        with owner_conn() as c:
            c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, mode, trigger, kind, investigation_id,"
                      " status, requested_label, started_at, finished_at, input_tokens, output_tokens)"
                      " VALUES (%s,%s,%s,%s,'llm','manual','investigation',%s,"
                      "'succeeded','x',%s,now(),0,0)",
                      (run, w["tid"], org, alarm, run, datetime.now(UTC) - timedelta(minutes=minutes_ago)))
            c.commit()


async def _over(w, org):
    async with session_scope("tenant", w["tid"]) as db:
        return await exceeded(db, w["tid"], org)


async def test_each_level_counts_its_own_analyses():
    w = world()
    other = make_organization(w["tid"], "Other")
    _settings("tenant", w["tid"], None, {"limits": {"analyses_per_hour": 6}})
    _settings("organization", w["tid"], w["bo"], {"limits": {"analyses_per_hour": 2}})
    _ran(w, other, 10, 4)
    assert await _over(w, w["bo"]) is None  # none of its own: the others' are not its
    _ran(w, w["bo"], 20, 2)
    over = await _over(w, w["bo"])
    assert over.code == "ai_limit_hourly" and over.used == 2
    assert timedelta(minutes=38) < over.until - datetime.now(UTC) < timedelta(minutes=41)
    # The tenant's holds for an organization with a higher value of its own.
    assert (await _over(w, other)).used == 6


async def test_an_automatic_investigation_waits_for_room(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    await _provider(client)
    _settings("tenant", w["tid"], None, {"limits": {"analyses_per_hour": 1},
                                             "automatic": {"enabled": True, "min_severity": "low"}})
    _ran(w, w["bo"], 50)
    with owner_conn() as c:
        c.execute("UPDATE alarms SET grouping_checked_at = now() WHERE id = %s", (w["alarm"],))
        c.commit()

    async def queue() -> uuid.UUID:
        async with session_scope("platform") as db:
            await runs.queue_automatic(db)
        with owner_conn() as c:
            return c.execute("SELECT id FROM ai_runs WHERE alarm_id = %s", (w["alarm"],)).fetchone()[0]
    run_id = await queue()
    assert await engine.run_analysis(run_id) == "queued"
    async with session_scope("platform") as db:
        run = await db.get(AiRun, run_id)
        assert run.status == "queued" and run.started_at is None
        assert timedelta(minutes=8) < run.not_before - datetime.now(UTC) < timedelta(minutes=11)
    # An analyst's request while there is no room: refused, and the one that waits keeps its place.
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")
    assert r.status_code == 409 and r.json()["error"]["code"] == "ai_limit_hourly"
    page = (await client.get("/api/v1/status")).json()
    assert next(x for x in page["pipeline"] if x["name"] == "analyses")["status"] == "ok"
    async with session_scope("platform") as db:
        assert run_id not in await turns.waiting(db)
    [shown] = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()
    assert shown["not_before"]
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET not_before = now() - interval '1 second' WHERE id = %s", (run_id,))
        c.commit()
    async with session_scope("platform") as db:
        assert await turns.waiting(db) == [run_id]
    # Not for ever.
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET created_at = now() - interval '25 hours' WHERE id = %s", (run_id,))
        c.commit()
    assert await engine.run_analysis(run_id) == "failed"


async def test_of_two_that_begin_together_one_has_the_last_place():
    w = world()
    _settings("tenant", w["tid"], None, {"limits": {"analyses_per_hour": 1}})
    _ran(w, w["bo"], 0, 2)
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running', finished_at = NULL")
        c.commit()
    async with session_scope("tenant", w["tid"]) as db:
        both = (await db.scalars(select(AiRun))).all()
        found = [await exceeded(db, w["tid"], w["bo"], besides=r) for r in both]
    assert sorted(x is None for x in found) == [False, True]


async def test_one_that_waited_ends_when_its_alarm_is_closed(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    await _provider(client)
    run = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET not_before = now(), trigger = 'automatic'")
        c.execute("UPDATE alarms SET state = 'closed', outcome = 'benign', closed_at = now() WHERE id = %s", (w["alarm"],))
        c.commit()
    assert await engine.run_analysis(uuid.UUID(run)) == "failed"
    async with session_scope("platform") as db:
        ended = await db.get(AiRun, uuid.UUID(run))
        assert (ended.error_code, ended.review_state) == ("alarm_closed", None)


async def test_a_case_that_waited_keeps_its_verdict_when_one_alarm_is_closed(client):
    """Its other alarms are open: the investigation goes on."""
    w = world()
    await sign_in(client, "admin@acme.test")
    await _provider(client)
    run = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    case = uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO cases (id, tenant_id, organization_id, title, severity, reason, alarm_count, subjects,"
                  " main_alarm_id, version) VALUES (%s,%s,%s,'C','high','manual',1,'[]',%s,1)",
                  (case, w["tid"], w["bo"], w["alarm"]))
        c.execute("UPDATE ai_runs SET not_before = now(), trigger = 'automatic', case_id = %s", (case,))
        c.execute("UPDATE alarms SET state = 'closed', outcome = 'benign', closed_at = now() WHERE id = %s", (w["alarm"],))
        c.commit()
    await engine.run_analysis(uuid.UUID(run))
    async with session_scope("platform") as db:
        assert (await db.get(AiRun, uuid.UUID(run))).error_code != "alarm_closed"


async def test_an_analysts_request_over_the_limit_is_refused_at_once(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    await _provider(client)
    _settings("tenant", w["tid"], None, {"limits": {"analyses_per_hour": 1}})
    _ran(w, w["bo"], 50)
    run = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run)) == "failed"


async def test_an_excluded_organization_starts_no_investigation(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    await _provider(client)
    _settings("organization", w["tid"], w["bo"], {"data": {"exclude_llm": True},
                                                   "automatic": {"enabled": True, "min_severity": "low"}})
    with owner_conn() as c:
        c.execute("UPDATE alarms SET grouping_checked_at = now()")
        c.commit()
    async with session_scope("platform") as db:
        assert (await runs.queue_automatic(db))["queued"] == 0
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")
    assert r.status_code == 409 and r.json()["error"]["code"] == "organization_excluded"


@pytest.mark.parametrize("level,asked", [("default", ["default", "low"]), ("high", ["high", "low"]), ("low", ["low"])])
async def test_a_check_cut_by_its_reasoning_is_asked_again_with_less(level, asked):
    from types import SimpleNamespace

    from app.investigation.agent import InvestigationRunner
    levels = []

    async def chat(provider, *_, **__):
        levels.append(provider.reasoning)
        cut = provider.reasoning != "low" or level == "low"
        return SimpleNamespace(truncated=cut, tool_calls=[{"name": "report_check", "arguments": {"ok": True}}])
    checker = ProviderAccess(id=uuid.uuid4(), name="M", kind="mistral", model="m", endpoint=None, api_version=None,
                             context_window=100_000, api_key=None, reasoning=level)
    runner = SimpleNamespace(checker=checker, _chat=chat, prompts=SimpleNamespace(tool=lambda t: t),
                             run=SimpleNamespace(id=uuid.uuid4()))
    report, why = await InvestigationRunner._report(runner, [])
    assert levels == asked and (report is None) == (level == "low") and why == ("reply_truncated" if level == "low" else None)
    assert checker.reasoning == level


def _resolved(platform: dict | None = None, tenant: dict | None = None):
    from app.models import AiSettings
    rows = (AiSettings(level="platform", data=platform or {}), AiSettings(level="tenant", data=tenant or {}))
    return ai_settings.resolve_rows(*rows, None)


def test_a_platform_maximum_of_zero_is_no_maximum():
    assert _resolved({"enforced": {"max_analyses_per_hour": 0}}).values["limits"]["analyses_per_hour"] == 30
    assert _resolved({"enforced": {"max_analyses_per_hour": 10}}).values["limits"]["analyses_per_hour"] == 10


def test_a_window_is_never_longer_than_the_idle_time():
    """Saved before the window of the hosts existed: it takes it from above."""
    c = _resolved(tenant={"correlation": {"idle_hours": 4, "ip_window_hours": 3}}).values["correlation"]
    assert (c["host_window_hours"], c["ip_window_hours"]) == (4, 3)


def test_the_fields_of_the_guardrails_page_are_left_to_it():
    """A section shared by two pages: each guardrail in it is changed on its page only."""
    in_correlation = {g.field for g in CATALOG if g.section == "correlation"}
    assert set(ai_settings.ON_GUARDRAILS["correlation"]) == in_correlation


@pytest.mark.parametrize("closed,created", [(59, 0), (60, 1)])
async def test_tuning_counts_every_false_positive(client, closed, created):
    w = world()
    _settings("tenant", w["tid"], None, {"tuning": {"enabled": True, "min_false_positives": 60}})
    for _ in range(closed):
        a = make_alarm(w["tid"], w["bo"], w["k"], "Noisy rule")
        with owner_conn() as c:
            c.execute("UPDATE alarms SET state='closed', outcome='false_positive', closed_at=now() WHERE id=%s", (a,))
            c.commit()
    assert (await tuning.scan())["created"] == created
    if created:
        await sign_in(client, "admin@acme.test")
        [p] = (await client.get("/api/v1/tuning")).json()
        assert p["false_positives"] == 60


async def test_the_scan_is_a_job_of_the_worker():
    assert await tuning.queue_scan() == {"queued": True}
    assert await tuning.queue_scan() == {"queued": False}  # one at a time
    await tuning.run_job()
    assert await tuning.queue_scan() == {"queued": True}
