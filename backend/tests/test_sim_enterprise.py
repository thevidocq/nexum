"""The companies at work of the simulator (`mssp-enterprise`): activities written from the first step to the last, what the
logs say of them, the change of scenario that keeps the settings, and the report."""

from collections import defaultdict
from datetime import timedelta

import pytest
from simulator import engine, logs, state, truth
from simulator.enterprise import everyday, timeline

from app.cases import grouping
from app.core.db import session_scope
from app.ingestion import runner
from app.sim import clear as clearing
from app.sim import report
from app.sim import service as sim
from tests.test_sim_clear import _set_up, kept, run_sql
from tests.test_simulator import q, simulator  # noqa: F401  (fixture)

NAME = "mssp-enterprise"


@pytest.fixture(scope="module")
def running():
    start = engine.now()
    return timeline.of(engine.load(NAME), start), start


def test_the_same_at_every_start_and_known_for_every_alarm(running):
    tl, start = running
    again = timeline.of(engine.load(NAME), start)
    for key in tl.scenario.sources:
        found = [i for i, _ in tl.incidents(key, start)]
        assert [(i.name, i.created) for i in found] == [(i.name, i.created) for i, _ in again.incidents(key, start)]
        assert 30 < len(found) < 90 and len({i.name for i in found}) == len(found)
        assert [i.created for i in found] == sorted(i.created for i in found) and all(i.activity and i.why for i in found)
        attacks = {i.activity for i in found if i.expected == truth.MALICIOUS}
        assert len(attacks) >= 3 and sum(i.expected != truth.MALICIOUS for i in found) > len(found) / 2


def _told(kind):
    """The alarms of an everyday activity, in thirty days of every company, with what the logs say of each."""
    start = engine.now()
    tl = timeline.of(engine.load(NAME), start)
    for key, source in tl.scenario.sources.items():
        for inc, _ in tl.incidents(key, start + timedelta(days=24)):
            if inc.kind == kind:
                yield tl.company(source), inc, inc.rows(None, None)


@pytest.mark.parametrize("kind", sorted(everyday.EVERYDAY))
def test_the_logs_decide_an_everyday_activity(kind):
    """What the rule says is not in the logs (false positive), or the days before show as much (benign)."""
    found = list(_told(kind))
    assert found
    for company, inc, rows in found:
        when, n = inc.created, int(inc.values["count"])
        if kind == "wrong_place":
            abroad = [r for r in rows["SigninLogs"] if r["Location"] != "IT"]
            assert {r["IPAddress"] for r in rows["SigninLogs"]} == {company.office_ip} == {inc.values["ip"]}
            assert len({r["UserPrincipalName"] for r in abroad}) == 7
        elif kind == "known_program":
            mine = rows["DeviceProcessEvents"]
            assert {r["SHA256"] for r in mine} == {inc.values["hash"]} and len({r["DeviceName"] for r in mine}) == 6
            assert all("Temp" not in r["ProcessCommandLine"] for r in mine)
            assert min(r["TimeGenerated"] for r in mine) < when - timedelta(days=8)
        elif kind == "moved_folder":
            assert [r["Operation"] for r in rows["OfficeActivity"]] == ["FileMoved"] * n
        elif kind == "renamed_photos":
            renamed = [r for r in rows["DeviceFileEvents"] if r["ActionType"] == "FileRenamed"]
            assert len(renamed) == n and not any("vssadmin" in r["ProcessCommandLine"] for r in rows["DeviceProcessEvents"])
        elif kind == "account_removed":
            assert all(r["ProcessCommandLine"].endswith("/delete") for r in rows["DeviceProcessEvents"])
        else:  # benign: on each of the days before, about as much
            table = {"daily_download": "OfficeActivity", "evening_shift": "DeviceLogonEvents", "news_feed": "DnsEvents",
                     "customer_delivery": "CommonSecurityLog"}[kind]
            days = defaultdict(int)
            for r in rows[table]:
                days[r["TimeGenerated"].date() if kind == "daily_download" else (when - r["TimeGenerated"]).days] += 1
            assert len(days) >= 7 and max(days.values()) <= 1.5 * min(days.values()), dict(days)


def test_the_other_activities_are_the_same_without_the_everyday_ones(monkeypatch):
    """Adding them changes nothing of what a running simulation has already given: names, numbers, times."""
    start = engine.now()

    def others():
        tl = timeline.of(engine.load(NAME), start)
        return {k: [(i.name, i.number, i.created) for i, _ in tl.incidents(k, start) if i.kind not in everyday.EVERYDAY]
                for k in tl.scenario.sources}
    now = others()
    monkeypatch.setattr(timeline.Timeline, "_everyday_of", lambda *_: (set(), []))
    assert others() == now and all(now.values())


@pytest.mark.parametrize("kind", sorted(timeline.ATTACKS))
def test_an_attack_is_one_story(running, kind):
    """Every alarm has something in common with an earlier one, its traces are before it and it has them all."""
    tl, start = running
    later = start + timedelta(days=12)
    for key in tl.scenario.sources:
        stories = defaultdict(list)
        for inc, _ in tl.incidents(key, later):
            if inc.kind == kind:
                stories[inc.activity].append(inc)
        for story in stories.values():
            seen: set[str] = set()
            for n, inc in enumerate(story):
                keys = (("user", "account"), ("host", "host"), ("ip", "ip"), ("ip_internal", "ip_internal"))
                mine = {inc.values[k] for k, e in keys if e in inc.template.entities}
                assert n == 0 or mine & seen, (inc.template.key, mine, seen)
                seen |= mine
                rows = [r for rows in inc.rows(None, None).values() for r in rows]
                assert rows and min(r["TimeGenerated"] for r in rows) < inc.created


def test_nobody_is_in_two_activities_in_the_same_days(running):
    tl, start = running
    for key, source in tl.scenario.sources.items():
        people = {p.user for p in tl.company(source).people[3:]}
        last: dict[str, engine.Incident] = {}
        for inc, _ in tl.incidents(key, start + timedelta(days=12)):
            user = inc.values["user"]
            if user not in people or "account" not in inc.template.entities:
                continue
            before = last.get(user)
            assert before is None or before.activity == inc.activity or inc.created - before.created > timedelta(days=1), user
            last[user] = inc


def test_the_logs_have_the_columns_of_their_tables_and_the_work_of_every_day(running):
    tl, start = running
    schemas = {name: {c for c, _ in cols} for name, cols in logs.SCHEMAS.items()}
    tables = logs.tables(tl, "osl-sentinel", start)
    for table, rows in tables.items():
        assert all(set(r) <= schemas[table] and r["TimeGenerated"] <= start for r in rows), table
    assert len({r["UserPrincipalName"] for r in tables["SigninLogs"]}) > 40  # everybody, not only who is in an alarm
    assert min(r["TimeGenerated"] for r in tables["SigninLogs"]) < start - timedelta(days=11)
    assert {r["ProcessCommandLine"] for r in tables["DeviceProcessEvents"] if r["FileName"] == "auditpol.exe"}


async def _loaded(transport, name):
    await sim.load(name, "it")
    await _fetched(transport)


async def _fetched(transport):
    for (cid,) in q("SELECT id FROM connectors ORDER BY name"):
        out = await runner.run_fetch(cid, job_id="t", transport=transport)
        assert out.status == "succeeded", out


async def test_another_scenario_keeps_the_settings(simulator):  # noqa: F811
    await sim.load("mssp-demo", "it")
    for (cid,) in q("SELECT id FROM connectors ORDER BY name"):
        await runner.run_fetch(cid, job_id="t", transport=simulator)
    await _set_up(q("SELECT id, tenant_id, organization_id FROM alarms LIMIT 1")[0])
    before, old = kept(), {n for (n,) in q("SELECT external_id FROM alarms")}
    for refused in ("load", "nothing"):  # none of its organizations, or no such scenario: everything stays
        with pytest.raises(sim.SimError):
            await clearing.clear(refused)
        assert state.running().scenario.name == "mssp-demo" and {n for (n,) in q("SELECT external_id FROM alarms")} == old

    done = await clearing.clear(NAME)
    assert done.alarms == len(old) and state.running().scenario.name == NAME
    after = kept()
    connectors, was = after.pop("connectors"), before.pop("connectors")
    assert after == before and len(connectors) == len(was)
    assert q("SELECT DISTINCT initial_lookback_hours FROM connectors") == [(145,)]
    assert q("SELECT changes->>'scenario' FROM audit_log WHERE action = 'simulator.cleared'") == [(NAME,)]
    await _fetched(simulator)
    new = {n for (n,) in q("SELECT external_id FROM alarms")}
    assert len(new) > 100 and not new & old


def test_the_report_counts_the_outcomes_of_who_was_wrong():
    """An alarm of a wrong rule closed as authorized is right on the attack, and is told apart."""
    def judged(ref, expected, outcome, result="right"):
        return report.Judged(ref, "An alarm", "BO", "sentinel", expected, outcome, result, "why")
    text = "\n".join(report.lines(report.Report(judged=[
        judged("#1", "false_positive", "false_positive"), judged("#2", "false_positive", "true_positive_authorized"),
        judged("#3", "benign", "benign"), judged("#4", "authorized", "benign"),
        judged("#5", "benign", "true_positive_malicious", "wrong")])))
    assert "with their own outcome: 2 of 4." in text and text.count("OTHER") == 1 and "#2" in text.split("OTHER")[1]


async def test_the_report_says_what_is_together(simulator):  # noqa: F811
    with pytest.raises(sim.SimError, match="truth is known"):
        await report.report()
    await _loaded(simulator, NAME)
    async with session_scope("platform") as db:
        while (await grouping.run(db))["checked"]:
            pass
    found = await report.report()
    assert found.alarms > 100 and len(found.attacks) >= 7 and not found.judged and found.waiting.total() > 80
    text = "\n".join(report.lines(found))
    assert f"of {len(found.attacks)}." in text and "none" in text

    # An attack in two cases, and one with something else beside it.
    attack = next(a for a in found.attacks if a.together and not a.others)  # the alarm taken out below is one of its own
    label = next(iter(attack.cases))
    alarm = q("SELECT a.id FROM alarms a JOIN cases c ON c.id = a.case_id WHERE c.number = %s ORDER BY a.created_at DESC LIMIT 1",
              int(label.split("-")[1]))[0][0]
    run_sql("UPDATE alarms SET case_id = NULL WHERE id = %s", alarm)
    again = await report.report()
    assert sum(a.together for a in again.attacks) == sum(a.together for a in found.attacks) - 1
