"""The period of an investigation's queries (never relative to now), the distance between alarms computed by Nexum,
and what the verdict's checker is given."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from connectors.secops import udm
from connectors.sentinel import kql
from connectors.splunk import spl

from app.investigation import verdict_check
from app.services.timespan import position

AT = datetime(2026, 12, 16, 15, 7, 41, tzinfo=UTC)


@pytest.mark.parametrize(("language", "text", "found"), [
    (kql, "SigninLogs | where TimeGenerated > ago(4h)", "ago()"),
    (kql, "SigninLogs | where TimeGenerated between (datetime(2026-12-16) .. now())", "now()"),
    (kql, "SigninLogs | where Msg has 'ago(4h)' // now()", None),
    (kql, "SigninLogs | where TimeGenerated > datetime(2026-12-16T15:00:00Z) | extend Snow = 1", None),
    (spl, 'index=auth earliest=-4h action=failure', "earliest=-4h"),
    (spl, 'index=auth earliest="-1d@d" latest=now', "earliest=-1d@d"),
    (spl, 'index=auth latest=now', "latest=now"),
    (spl, 'index=auth | where _time > relative_time(now(), "-4h")', "relative_time()"),
    (spl, 'index=auth earliest=1766000000 latest="12/16/2026:15:00:00" | stats earliest(_time) as first', None),
    (spl, 'index=auth "now()" | head 5', None),
    (udm, 'principal.ip = "10.0.0.1" AND metadata.event_timestamp.seconds > timestamp.current_seconds() - 3600',
     "timestamp.current_seconds()"),
    (udm, 'principal.hostname = "now()"', None),
])
def test_times_that_count_from_now(language, text, found):
    assert language.relative_time(text) == found


def test_position():
    def at(text: str) -> datetime:
        return datetime.fromisoformat(text).replace(tzinfo=UTC)

    assert position(at("2026-12-16T12:50:06"), AT) == "2 h 17 min before"
    assert position(at("2026-12-16T21:55:08"), AT) == "6 h 47 min after"
    assert position(at("2026-12-17T08:04:49"), AT) == "16 h 57 min after"
    assert position(AT + timedelta(days=2, hours=3, minutes=5), AT) == "2 d 3 h after"
    assert position(AT + timedelta(seconds=20), AT) == "at the same time"
    assert position(None, AT) is None


def _asked(steps, **context) -> str:
    verdict = {"outcome": "false_positive", "confidence": 0.8123, "summary": "x"}
    alarm = {"title": "Internal port scan", **context}
    return verdict_check.judge_messages(verdict, alarm, steps, "Italian", False)[1]["content"]


def test_the_checker_gets_the_other_alarms_and_the_period_of_each_query():
    steps = [{"seq": 6, "kind": "query", "status": "ok", "data": {
        "query": "SigninLogs", "row_count": 0, "start": "2026-12-16T12:00:00+00:00", "end": "2026-12-17T09:00:00+00:00"}},
        {"seq": 7, "kind": "related", "status": "ok", "data": {"value": "OSL-EHR02", "items": [
            {"reference": "#1205", "title": "Port scan", "first_event_at": "2026-12-16T21:55:08+00:00"}]}}]
    sent = _asked(steps, chain_candidates={"alarms": [{"key": "C1", "ref": "#1198", "from_this_alarm": "2 h 17 min before"}]})
    assert "#1198" in sent and "2 h 17 min before" in sent and "#1205" in sent
    assert '"period": {"from": "2026-12-16T12:00:00+00:00", "to": "2026-12-17T09:00:00+00:00"}' in sent
    assert "0.8123" not in sent  # the confidence is not the checker's business
    assert "OTHER ALARMS" not in _asked(steps)


def test_the_checker_is_told_which_steps_were_left_out():
    steps = [{"seq": n, "kind": "query", "status": "ok", "data": {"query": "x" * 790, "answer": "y" * 790}} for n in range(1, 31)]
    sent = json.loads(verdict_check.evidence(steps, False))
    shown = [s["step"] for s in sent[1:]]
    assert [s["step"] for s in sent[0]["left_out_for_length"]] == list(range(1, shown[0])) and shown[-1] == 30
