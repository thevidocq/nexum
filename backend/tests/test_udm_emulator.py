"""The UDM search of the simulated Google SecOps (`simulator/udm.py`)."""

import pytest
from simulator import udm

EVENT = {"metadata": {"eventType": "PROCESS_LAUNCH", "eventTimestamp": "2027-01-01T10:00:00.000000Z"},
         "principal": {"hostname": "BO-FS02", "ip": ["10.10.4.10", "45.1.2.3"], "user": {"userid": "m.conti"}},
         "target": {"port": 443, "process": {"commandLine": r"cmd.exe /c C:\Ops\a.cmd", "file": {"sha256": "ab12"}}},
         "securityResult": [{"action": ["BLOCK"]}]}


@pytest.mark.parametrize(("text", "found"), [
    ('metadata.event_type = "PROCESS_LAUNCH" principal.hostname = "BO-FS02"', True),  # side by side: both
    ("metadata.event_type = PROCESS_LAUNCH", True),
    ('metadata.event_type IN ("USER_LOGIN", "PROCESS_LAUNCH")', True),
    ('principal.hostname = "bo-fs02"', False),
    ('principal.hostname = "bo-fs02" nocase', True),
    ('strings.to_lower(principal.hostname) = "bo-fs02"', True),
    ('ip = "45.1.2.3"', True),
    ('hash = "ab12" AND user = "m.conti" AND hostname = /^BO-/', True),
    ('net.ip_in_range_cidr(principal.ip, "10.0.0.0/8")', True),
    ('NOT net.ip_in_range_cidr(principal.ip, "10.0.0.0/8")', False),
    ('any principal.ip = "45.1.2.3"', True),
    ('all principal.ip = "45.1.2.3"', False),
    (r'target.process.command_line = "cmd.exe /c C:\\Ops\\a.cmd"', True),
    (r're.regex(target.process.command_line, "\\.cmd$")', True),
    (r'target.process.command_line = /ops\\a\.CMD/ nocase', True),
    ('strings.contains(target.process.command_line, "Ops")', True),
    ('target.port >= 400 AND target.port < 500', True),
    ('$e.principal.hostname = "BO-FS02" AND security_result.action = "BLOCK"', True),
    ('src.hostname != ""', False),
    ('metadata.event_timestamp.seconds > 1767261600', True),
])
def test_conditions(text, found):
    assert udm.compile_query(text)(EVENT) is found


@pytest.mark.parametrize("text", [
    "", "hostname", "principal.hostname =", 'principal.hostname = "a" OR', 'foo = "x"', '(principal.hostname = "a"',
    "math.abs(target.port) > 1", "principal.hostname = /[/", 're.regex(principal.hostname, "[")', 'principal.hostname "a"'])
def test_what_it_cannot_do_is_refused(text):
    with pytest.raises(udm.UdmError):
        udm.compile_query(text)
