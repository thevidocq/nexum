import pytest

from app.connectors.contract import ConnectorError, Context
from mentis_secops_soar import connector as so

BASE = "https://acme.siemplify-soar.com"


def ctx(fake_http, routes):
    return Context(config={"url": BASE}, secrets={"api_key": "k"}, http=fake_http(routes))


def test_playbooks_and_attach(fake_http, ok):
    c = ctx(fake_http, [("POST", BASE + "/api/external/v1/playbooks/GetWorkflowMenuCards",
                         ok(200, [{"name": "Phishing response", "isEnabled": True}, {"name": "Off", "isEnabled": False}])),
                        ("POST", BASE + "/api/external/v1/playbooks/AttachWorkflowToCase", ok(200, True))])
    [p] = so.run(c, "playbooks", {})
    assert p.id == "Phishing response" and c.http.requests[0]["headers"]["AppKey"] == "k"
    r = so.act(c, "run_playbook", {"playbook": p.id, "source_incident_id": "1234"})
    assert c.http.requests[-1]["json"] == {"cyberCaseId": 1234, "wfName": "Phishing response", "shouldRunAutomatic": True}
    assert r.fields["Case"] == "1234"


def test_needs_a_case(fake_http, ok):
    with pytest.raises(ConnectorError):
        so.act(ctx(fake_http, []), "run_playbook", {"playbook": "x", "source_incident_id": "abc"})
