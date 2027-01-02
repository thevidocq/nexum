"""The simulator's logs hold what its alarms say: an investigation is not to spend its time on a difference of ours."""

from collections import Counter
from datetime import timedelta

from simulator import engine, kql, logs, truth, udm_events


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


def test_the_network_alarms_have_their_logs_and_can_be_decided():
    now = engine.now()
    tl = engine.Timeline(engine.load("mssp-demo"), now - timedelta(days=5))
    scans, beacons, authorized = 0, 0, set()
    schemas = {name: [c for c, _ in cols] for name, cols in logs.SCHEMAS.items()}
    for source in tl.scenario.sources:
        rows = logs.tables(tl, source, now)
        for inc, _ in tl.incidents(source, now):
            v, n = inc.values, int(inc.values["count"])
            if inc.created < now - timedelta(days=4):
                continue
            t0 = inc.created - timedelta(minutes=12)
            if inc.template.key == "port_scan":
                scans += 1
                found = [r for r in rows["CommonSecurityLog"] if r["SourceIP"] == v["ip_internal"]
                         and t0 <= r["TimeGenerated"] <= t0 + timedelta(minutes=5)]
                assert len({r["DestinationPort"] for r in found}) == n and len({r["DestinationIP"] for r in found}) == 40
                assert set(found[0]) == set(schemas["CommonSecurityLog"])
                scanner = {r["AccountName"] == "svc_vulnscan" for r in rows["DeviceProcessEvents"]
                           if r["DeviceName"] == v["host"] and r["TimeGenerated"] == t0 - timedelta(seconds=20)}
                assert scanner == {truth.of(tl.scenario.seed, inc) == truth.AUTHORIZED}
                authorized |= scanner
            elif inc.template.key == "dns_beaconing":
                beacons += 1
                assert sum(r["Name"] == v["domain_bad"] and r["ClientIP"] == v["ip_internal"] for r in rows["DnsEvents"]) >= n
    assert scans > 3 and beacons > 3 and authorized == {True, False}
    out = kql.run("CommonSecurityLog | where DestinationPort == 445 | summarize count() by DeviceAction", rows, now, schemas)
    assert out
    kinds = Counter(e["udm"]["metadata"]["eventType"] for e in udm_events.of(rows, now - timedelta(days=30), now))
    assert kinds["NETWORK_CONNECTION"] == len(rows["CommonSecurityLog"]) and kinds["NETWORK_DNS"] == len(rows["DnsEvents"])


def test_a_host_has_one_address():
    now = engine.now()
    tl = engine.Timeline(engine.load("mssp-demo"), now - timedelta(days=5))
    for source in tl.scenario.sources:
        pairs = {(i.values["host"], i.values["ip_internal"]) for i, _ in tl.incidents(source, now)}
        assert len(pairs) == len({h for h, _ in pairs}) == len({ip for _, ip in pairs}) > 3


def test_a_suspicious_sign_in_can_be_decided():
    now = engine.now()
    tl = engine.Timeline(engine.load("mssp-demo"), now - timedelta(days=10))
    seen = Counter()
    for source in tl.scenario.sources:
        rows = logs.tables(tl, source, now)
        for inc, _ in tl.incidents(source, now):
            what, v = truth.of(tl.scenario.seed, inc), inc.values
            if inc.template.key not in ("impossible_travel", "anonymous_ip") or inc.created < now - timedelta(days=5):
                continue
            seen[inc.template.key, what] += 1
            t0 = inc.created - timedelta(minutes=12)
            signins = [r for r in rows["SigninLogs"] if r["IPAddress"] == v["ip"] and r["UserPrincipalName"] == v["upn"]]
            suspicious = next(r for r in signins if r["TimeGenerated"] == t0)
            assert suspicious["AuthenticationRequirement"] == "singleFactorAuthentication"  # as the alarm says
            after = [r["Operation"] for r in rows["OfficeActivity"] if r["ClientIP"] == v["ip"]]
            changed = [r for r in rows["AuditLogs"] if r["IPAddress"] == v["ip"]]
            if what == truth.MALICIOUS and inc.created < now - timedelta(minutes=30):
                assert "New-InboxRule" in after and changed and "unregistered" in suspicious["DeviceDetail"]
                assert len(signins) == 1
            elif what == truth.AUTHORIZED:
                assert not after and not changed and "compliant" in suspicious["DeviceDetail"] and len(signins) == 5
    assert all(seen[k] for k in (("impossible_travel", truth.MALICIOUS), ("impossible_travel", truth.AUTHORIZED),
                                 ("anonymous_ip", truth.MALICIOUS))) and not seen["anonymous_ip", truth.AUTHORIZED]
