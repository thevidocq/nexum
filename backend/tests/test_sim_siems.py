"""The six companies on three SIEMs (`mssp-enterprise-siems`): the same attacks on each, the alarms of each imported by its own
connector, the change of scenario that replaces the connectors and keeps the settings, and the report by SIEM."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from connectors.secops import PLUGIN as SECOPS
from simulator import engine, logs, state, truth, udm, udm_events
from simulator.enterprise import timeline

from app.ingestion import runner
from app.sim import clear as clearing
from app.sim import report
from app.sim import service as sim
from tests.test_sim_clear import _set_up, run_sql
from tests.test_simulator import q, simulator  # noqa: F401  (fixture)

NAME = "mssp-enterprise-siems"
# What has already happened depends on the hour: in the evening every kind of event of the scenario is there.
MOMENT = datetime(2027, 1, 1, 20, tzinfo=UTC)


async def _fetched(transport):
    for (cid,) in q("SELECT id FROM connectors ORDER BY name"):
        out = await runner.run_fetch(cid, job_id="t", transport=transport)
        assert out.status == "succeeded", out


def test_every_siem_has_the_same_attacks():
    start = MOMENT
    tl = timeline.of(engine.load(NAME), start)
    attacks, companies = defaultdict(list), defaultdict(int)
    for key, source in tl.scenario.sources.items():
        companies[source.type] += 1
        found = [i for i, _ in tl.incidents(key, start)]
        later = tl.incidents(key, start + timedelta(days=1))
        attacks[source.type] += [i.kind for i, _ in later if i.expected == truth.MALICIOUS]
        other = {"splunk": "Splunk Enterprise Security", "secops": "Google SecOps"}.get(source.type)
        assert not other or all("Microsoft Sentinel" not in i.template.products for i in found)
    assert dict(companies) == {"sentinel": 2, "splunk": 2, "secops": 2}
    assert all(set(kinds) == set(timeline.ATTACKS) for kinds in attacks.values())


def test_google_events_say_all_that_the_logs_say():
    start = MOMENT
    tl = timeline.of(engine.load(NAME), start)
    tables = logs.tables(tl, "bo-secops", start)
    events = udm_events.of(tables, start - timedelta(days=14), start + timedelta(seconds=1))
    assert len(events) == sum(len(rows) for name, rows in tables.items() if name in udm_events.TABLES)

    def count(text):
        test = udm.compile_query(text)
        return sum(test(e["udm"]) for e in events)
    rules = [r for r in tables["OfficeActivity"] if r["Operation"] == "New-InboxRule"]
    mail = 'metadata.event_type = "EMAIL_UNCATEGORIZED"'
    assert rules and count(mail + ' AND security_result.summary = "New-InboxRule"') == len(rules)
    renamed = [r for r in tables["DeviceFileEvents"] if r["ActionType"] == "FileRenamed"]
    assert renamed and count('metadata.event_type = "FILE_MOVE" AND src.file.full_path != ""') == len(renamed)
    desk = [r for r in tables["DeviceLogonEvents"] if r["LogonType"] == "RemoteInteractive"]
    assert desk and count('extensions.auth.mechanism = "REMOTE_INTERACTIVE"') == len(desk)


async def test_from_sentinel_to_three_siems_and_back(simulator):  # noqa: F811
    await sim.load("mssp-enterprise", "it")
    await _fetched(simulator)
    await _set_up(q("SELECT a.id, a.tenant_id, a.organization_id FROM alarms a JOIN organizations o ON o.id = a.organization_id"
                    " WHERE o.code = 'ENN' LIMIT 1")[0])
    settings, users = q("SELECT * FROM ai_settings"), q("SELECT id, password_hash FROM users ORDER BY id")
    organizations = dict(q("SELECT code, id FROM organizations"))

    done = await clearing.clear(NAME)
    assert sorted(done.removed) == ["BO-SENTINEL", "ENN-SENTINEL"] and len(done.added) == 5 and done.sources == 6
    assert q("SELECT * FROM ai_settings") == settings and q("SELECT id, password_hash FROM users ORDER BY id") == users
    now = dict(q("SELECT code, id FROM organizations"))
    assert len(now) == 6 and organizations.items() <= now.items()
    await _fetched(simulator)
    found = dict(q("SELECT c.type, count(*) FROM alarms a JOIN connectors c ON c.id = a.connector_id GROUP BY 1"))
    assert set(found) == {"sentinel", "splunk", "secops"} and min(found.values()) > 50

    again = await clearing.clear(NAME)
    assert not again.removed and not again.added and again.sources == 6  # the same sources: nothing to replace
    back = await clearing.clear("mssp-enterprise")
    assert back.sources == 3 and len(back.removed) == 5 and state.running().scenario.name == "mssp-enterprise"
    assert dict(q("SELECT code, id FROM organizations")) == now  # those without a source stay, with what is set up in them
    await _fetched(simulator)


async def test_the_report_compares_the_siems(simulator):  # noqa: F811
    await sim.load(NAME, "it")
    await _fetched(simulator)
    alarm = q("SELECT a.id, a.tenant_id, a.organization_id FROM alarms a JOIN connectors c ON c.id = a.connector_id"
              " WHERE c.type = 'splunk' LIMIT 1")[0]
    run_sql("INSERT INTO ai_runs (id, investigation_id, tenant_id, organization_id, alarm_id, kind, mode, trigger, status,"
            " requested_label, input_tokens, output_tokens, started_at, finished_at)"
            " SELECT x, x, %s, %s, %s, 'investigation', 'hybrid', 'manual', 'succeeded', 't', 0, 0,"
            " now() - interval '10 minutes', now() FROM gen_random_uuid() x", alarm[1], alarm[2], alarm[0])
    run_sql("INSERT INTO investigation_steps (id, tenant_id, run_id, alarm_id, seq, kind, status, data, version)"
            " SELECT gen_random_uuid(), tenant_id, id, alarm_id, n, 'query', CASE n WHEN 1 THEN 'refused' ELSE 'ok' END, '{}', 1"
            " FROM ai_runs, generate_series(1, 4) n")
    found = await report.report()
    assert found.alarms == q("SELECT count(*) FROM alarms")[0][0]  # two sources of Google have cases with the same numbers
    w = found.work["splunk"]
    assert (w.investigations, round(w.minutes), w.queries, w.unanswered) == (1, 10, 4, 1) and set(found.work) == set(report.SIEMS)
    assert all(sum(a.siem == s for a in found.attacks) >= 6 for s in report.SIEMS)
    text = "\n".join(report.lines(found))
    assert "By SIEM:" in text and all(name in text for name in report.SIEMS.values()) and "1/4" in text


async def test_the_rare_events_of_google_are_in_its_schema(simulator):  # noqa: F811
    from tests.test_secops import connector
    state.start(NAME)
    source = connector(simulator)
    source.config["customer_id"] = "bo-secops"
    assert SECOPS.type_id == "secops"
    names = {t.name for t in await source.schema()}
    start = MOMENT
    events = udm_events.of(logs.tables(state.running(), "bo-secops", start), start - timedelta(days=14), start)
    assert names == {e["udm"]["metadata"]["eventType"] for e in events} and "EMAIL_UNCATEGORIZED" in names
