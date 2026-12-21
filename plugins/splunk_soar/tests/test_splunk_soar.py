from app.connectors.contract import Context
from mentis_splunk_soar import connector as ss

BASE = "https://soar.example.com"


def ctx(fake_http, routes):
    return Context(config={"url": BASE}, secrets={"token": "tk"}, http=fake_http(routes))


def test_playbooks(fake_http, ok):
    c = ctx(fake_http, [("GET", BASE + "/rest/playbook", ok(200, {"data": [{"id": 7, "name": "block_ip", "scm": "local"}]}))])
    [r] = ss.run(c, "playbooks", {})
    assert r.id == "7" and r.title == "local/block_ip" and c.http.requests[0]["headers"]["ph-auth-token"] == "tk"


def test_run_makes_container_then_runs(fake_http, ok):
    c = ctx(fake_http, [("POST", BASE + "/rest/container", ok(200, {"existing_container_id": 42})),
                        ("POST", BASE + "/rest/playbook_run", ok(200, {"playbook_run_id": 99}))])
    r = ss.act(c, "run_playbook", {"playbook": "7", "alarm_ref": "#1060", "alarm_title": "Impossible travel",
                                   "alarm_severity": "high", "alarm_url": "https://nexum/alarms/1", "entities": "account: a"})
    assert c.http.requests[0]["json"]["source_data_identifier"] == "nexum-https://nexum/alarms/1"  # unique per alarm
    assert c.http.requests[1]["json"] == {"container_id": 42, "playbook_id": 7, "scope": "new", "run": True}
    assert r.id == "99" and r.url == BASE + "/mission/42"
