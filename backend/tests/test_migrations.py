"""The migrated database is the one the models describe."""

import pathlib

from alembic import command
from alembic.config import Config

from tests.conftest import make_alarm, owner_conn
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
