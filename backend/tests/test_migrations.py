"""The migrated database is the one the models describe."""

import pathlib
import uuid

from alembic import command
from alembic.config import Config

from tests.conftest import make_alarm, make_user, owner_conn
from tests.test_ai import world

BACKEND = pathlib.Path(__file__).resolve().parents[1]


def test_the_models_match_the_migrated_database():
    """Raises with the differences: a model changed without its migration, or a constraint named otherwise."""
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    command.check(config)


def test_occurrences_from_other_addresses_leave_their_series():
    """0049: an open alarm that came from another public address is no longer hidden behind the first of its series."""
    w = world()
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    away, away_again, same = (make_alarm(w["tid"], w["bo"], w["k"], "Travel") for _ in range(3))
    command.downgrade(config, "0048")
    try:
        with owner_conn() as c:
            for a, ip in ((away, "193.40.29.117"), (away_again, "193.40.29.117"), (same, "185.220.101.4")):
                c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s, %s, 'ip', %s)",
                          (w["tid"], a, ip))
                c.execute("UPDATE alarms SET duplicate_of = %s, state = 'in_series', grouping_checked_at = now() WHERE id = %s",
                          (w["alarm"], a))
    finally:
        command.upgrade(config, "head")
    with owner_conn() as c:
        rows = {r[0]: r[1:] for r in c.execute(
            "SELECT id, duplicate_of, state, grouping_checked_at IS NULL FROM alarms").fetchall()}
        entries = c.execute("SELECT alarm_id FROM journal_entries WHERE details->>'event' = 'separated'").fetchall()
    assert rows[away] == (None, "new", True) and rows[away_again][:2] == (away, "in_series")
    assert rows[same][:2] == (w["alarm"], "in_series") and entries == [(away,)]


def test_occurrences_that_are_not_identical_leave_their_series():
    """0056: the same alarm on another host is no longer hidden behind the first of its series."""
    w = world()
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    other, other_again, same = (make_alarm(w["tid"], w["bo"], w["k"], "Malware") for _ in range(3))
    command.downgrade(config, "0055")
    try:
        with owner_conn() as c:
            for a, host in ((other, "BO-WS-0200"), (other_again, "bo-ws-0200.corp.local"), (same, "bo-ws-0114.corp.local")):
                for typ, value in (("host", host), ("account", "BANCAORIZZONTE\\a.ferri")):
                    c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s, %s, %s, %s)",
                              (w["tid"], a, typ, value))
                c.execute("UPDATE alarms SET duplicate_of = %s, state = 'in_series', grouping_checked_at = now() WHERE id = %s",
                          (w["alarm"], a))
    finally:
        command.upgrade(config, "head")
    with owner_conn() as c:
        rows = {r[0]: r[1:] for r in c.execute(
            "SELECT id, duplicate_of, state, grouping_checked_at IS NULL FROM alarms").fetchall()}
        entries = c.execute("SELECT alarm_id FROM journal_entries WHERE details->>'event' = 'separated'").fetchall()
    assert rows[other] == (None, "new", True) and rows[other_again][:2] == (other, "in_series")
    assert rows[same][:2] == (w["alarm"], "in_series") and entries == [(other,)]


def test_the_cases_get_what_their_lead_had():
    """0050 and 0051, on cases as they are on a system in use: alarms with other owners and states than the lead, a closed
    case, verdicts to decide and investigations going on."""
    w = world()
    ana, bob = make_user("ana@acme.test", "analyst", w["tid"]), make_user("bob@acme.test", "analyst", w["tid"])
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    names = ("lead", "free", "other", "repeat", "done", "loose", "taken", "over", "over2")
    a = {n: make_alarm(w["tid"], w["bo"], w["k"], n) for n in names}
    cases = {n: uuid.uuid4() for n in ("open", "unowned", "closed")}
    runs = {n: uuid.uuid4() for n in ("verdict", "own", "own_active", "part_active", "case_active")}
    command.downgrade(config, "0049")
    try:
        with owner_conn() as c:
            for name, lead in (("open", "lead"), ("unowned", "loose"), ("closed", "over")):
                c.execute("INSERT INTO cases (id, tenant_id, organization_id, title, subjects, reason, severity, alarm_count, "
                          "status, version, lead_alarm_id) VALUES (%s, %s, %s, 'x', '[]', 'grouping', 'high', 2, 'to_verify', "
                          "1, %s)", (cases[name], w["tid"], w["bo"], a[lead]))
            for name, case, state, owner, outcome in (
                    ("lead", "open", "escalated", ana, None), ("free", "open", "new", None, None),
                    ("other", "open", "acknowledged", bob, None), ("repeat", "open", "in_series", None, None),
                    ("done", "open", "closed", bob, "benign"), ("loose", "unowned", "new", None, None),
                    ("taken", "unowned", "waiting_organization", bob, None), ("over", "closed", "closed", ana, "benign"),
                    ("over2", "closed", "closed", ana, "true_positive_malicious")):
                c.execute("UPDATE alarms SET case_id = %s, case_status = 'to_verify', state = %s, owner_id = %s, outcome = %s "
                          "WHERE id = %s", (cases[case], state, owner, outcome, a[name]))
            c.execute("UPDATE alarms SET duplicate_of = %s WHERE id = %s", (a["lead"], a["repeat"]))
            for name, alarm, trigger, status, review in (
                    ("verdict", "lead", "automatic", "succeeded", "needs_analyst"),
                    ("own", "other", "manual", "succeeded", "awaiting"), ("own_active", "free", "manual", "running", None),
                    ("part_active", "free", "case", "queued", None), ("case_active", "loose", "automatic", "queued", None)):
                c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, mode, trigger, status, kind, "
                          "investigation_id, requested_label, review_state, input_tokens, output_tokens) VALUES "
                          "(%s, %s, %s, %s, 'llm', %s, %s, 'investigation', %s, 'x', %s, 0, 0)",
                          (runs[name], w["tid"], w["bo"], a[alarm], trigger, status, runs[name], review))
    finally:
        command.upgrade(config, "head")
    with owner_conn() as c:
        got = {r[0]: r[1:] for r in c.execute("SELECT id, state, owner_id, outcome, main_alarm_id FROM cases").fetchall()}
        alarms = {r[0]: r[1:] for r in c.execute("SELECT id, state, owner_id FROM alarms").fetchall()}
        after = {r[0]: r[1:] for r in c.execute("SELECT id, case_id, status, review_state FROM ai_runs").fetchall()}
        told = {r[0] for r in c.execute("SELECT alarm_id FROM journal_entries WHERE details->>'event' = 'owner_from_case'")}
    assert got[cases["open"]] == ("escalated", ana, None, a["lead"])
    assert got[cases["unowned"]] == ("waiting_organization", bob, None, a["loose"])
    assert got[cases["closed"]] == ("closed", ana, "true_positive_malicious", a["over"])
    assert {alarms[a[n]] for n in ("lead", "free", "other")} == {("escalated", ana)}
    assert alarms[a["repeat"]] == ("in_series", None) and alarms[a["done"]] == ("closed", bob)
    assert alarms[a["loose"]] == alarms[a["taken"]] == ("waiting_organization", bob)
    assert told == {a["free"], a["other"], a["loose"]}
    assert after[runs["verdict"]] == (cases["open"], "succeeded", "needs_analyst")
    assert after[runs["own"]] == (None, "succeeded", "in_case") and after[runs["case_active"]][0] == cases["unowned"]
    assert after[runs["own_active"]][1] == "failed" and after[runs["part_active"]][1] == "queued"
