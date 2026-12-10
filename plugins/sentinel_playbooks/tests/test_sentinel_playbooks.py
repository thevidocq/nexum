import pytest

from app.connectors.contract import ConnectorError, Context
from mentis_sentinel_playbooks import connector as sp

T = "11111111-2222-3333-4444-555555555555"
SUB = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
CFG = {"tenant_id": T, "client_id": "app", "subscription_id": SUB, "resource_group": "rg-sec", "workspace": "ws1",
       "playbooks_resource_group": "rg-pb"}
PB = f"/subscriptions/{SUB}/resourceGroups/rg-pb/providers/Microsoft.Logic/workflows/Block-User"
TOKEN = ("POST", f"https://login.microsoftonline.com/{T}/oauth2/v2.0/token", None)


def ctx(fake_http, ok, routes):
    return Context(config=CFG, secrets={"client_secret": "s"},
                   http=fake_http([(TOKEN[0], TOKEN[1], ok(200, {"access_token": "tok", "expires_in": 3600})), *routes]))


def test_lists_enabled_playbooks(fake_http, ok):
    body = {"value": [{"id": PB, "name": "Block-User", "properties": {"state": "Enabled"}},
                      {"id": PB + "2", "name": "Old", "properties": {"state": "Disabled"}}]}
    c = ctx(fake_http, ok, [("GET", f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/rg-pb/", ok(200, body))])
    [r] = sp.run(c, "playbooks", {})
    assert r.id == PB and r.title == "Block-User" and r.url.startswith("https://portal.azure.com/#@" + T)


def test_run_playbook_on_incident(fake_http, ok):
    inc = "06cc536b-dfc0-5fab-bffe-cb25b58cfe83"
    url = (f"https://management.azure.com/subscriptions/{SUB}/resourceGroups/rg-sec/providers/Microsoft.OperationalInsights/"
           f"workspaces/ws1/providers/Microsoft.SecurityInsights/incidents/{inc}/runPlaybook")
    c = ctx(fake_http, ok, [("POST", url, ok(204, None))])
    r = sp.act(c, "run_playbook", {"playbook": PB, "source_incident_id": inc})
    req = c.http.requests[-1]
    assert req["json"] == {"logicAppsResourceId": PB, "tenantId": T} and r.fields["State"] == "Started"
    assert any(url.startswith(p) for p in sp.write_posts(CFG))


def test_refuses_other_subscription_and_no_incident(fake_http, ok):
    c = ctx(fake_http, ok, [])
    other = PB.replace(SUB, "ffffffff-bbbb-cccc-dddd-eeeeeeeeeeee")
    with pytest.raises(ConnectorError):
        sp.act(c, "run_playbook", {"playbook": other, "source_incident_id": "x"})
    with pytest.raises(ConnectorError):
        sp.act(c, "run_playbook", {"playbook": PB, "source_incident_id": ""})
