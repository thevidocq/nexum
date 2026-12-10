from app.connectors.contract import Context
from mentis_cortex_xsoar import connector as cx

BASE = "https://api-acme.xdr.eu.paloaltonetworks.com/xsoar"


def ctx(fake_http, routes, **cfg):
    return Context(config={"url": BASE, "api_key_id": "12", **cfg}, secrets={"api_key": "k"}, http=fake_http(routes))


def test_playbooks_search_is_a_read(fake_http, ok):
    c = ctx(fake_http, [("POST", BASE + "/playbook/search", ok(200, {"playbooks": [{"id": "pb-1", "name": "Isolate host"}]}))])
    [r] = cx.run(c, "playbooks", {})
    assert r.id == "pb-1" and c.http.requests[0]["headers"]["x-xdr-auth-id"] == "12"
    assert cx.read_posts({"url": BASE}) == [BASE + "/playbook/search"]


def test_run_creates_incident_with_playbook(fake_http, ok):
    c = ctx(fake_http, [("POST", BASE + "/incident", ok(200, {"id": "321"}))], console_url="https://acme.xsoar.example")
    r = cx.act(c, "run_playbook", {"playbook": "pb-1", "alarm_ref": "#1", "alarm_title": "T", "alarm_severity": "critical"})
    body = c.http.requests[0]["json"]
    assert body["playbookId"] == "pb-1" and body["severity"] == 4 and body["createInvestigation"] is True
    assert r.id == "321" and r.url == "https://acme.xsoar.example/#/Details/321"
