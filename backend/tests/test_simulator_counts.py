"""The simulator's logs hold what its alarms say: an investigation is not to spend its time on a difference of ours."""

from collections import Counter
from datetime import timedelta

from simulator import engine, logs


def test_a_brute_force_and_a_ransomware_have_as_many_events_as_the_alarm_says():
    now = engine.now()
    tl = engine.Timeline(engine.load("mssp-demo"), now - timedelta(days=2))
    said, found = Counter(), Counter()
    for source in tl.scenario.sources:
        since = now - timedelta(days=logs.WINDOW_DAYS)
        for inc, _ in tl.incidents(source, now):
            if inc.template.key in ("brute_force", "ransomware_behavior") and inc.created >= since:
                said[inc.template.key] += int(inc.values["count"])
        rows = logs.tables(tl, source, now)
        found["brute_force"] += sum(r["ActionType"] == "LogonFailed" for r in rows["DeviceLogonEvents"])
        found["ransomware_behavior"] += sum(r["ActionType"] == "FileRenamed" for r in rows["DeviceFileEvents"])
    assert said["brute_force"] > 60 and said == found
