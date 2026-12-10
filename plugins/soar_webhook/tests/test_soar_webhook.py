import pytest

from app.connectors.contract import ConnectorError, Context
from mentis_soar_webhook import connector as wh

URL = "https://hooks.example.com/nexum"
CFG = {"url": URL, "playbooks": "block-ip | Block IP\nreset-password\n"}


def test_lists_and_sends(fake_http, ok):
    c = Context(config=CFG, secrets={"token": "t"}, http=fake_http([("POST", URL, ok(200, {"id": "r-1", "url": "https://soar/r-1"}))]))
    assert [(r.id, r.title) for r in wh.run(c, "playbooks", {})] == [("block-ip", "Block IP"), ("reset-password", "reset-password")]
    r = wh.act(c, "run_playbook", {"playbook": "block-ip", "alarm_ref": "#1"})
    req = c.http.requests[0]
    assert req["headers"]["Authorization"] == "Bearer t" and req["json"]["playbook"] == "block-ip"
    assert req["json"]["alarm"]["alarm_ref"] == "#1" and r.id == "r-1" and r.url == "https://soar/r-1"


def test_refuses_unlisted(fake_http, ok):
    with pytest.raises(ConnectorError):
        wh.act(Context(config=CFG, secrets={}, http=fake_http([])), "run_playbook", {"playbook": "other"})
