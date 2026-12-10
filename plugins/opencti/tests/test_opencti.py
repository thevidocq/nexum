import pytest

from app.connectors.contract import ConnectorError, Context
from mentis_opencti import connector as oc

BASE = "https://cti.example.com"
OBS = {"id": "1b2c3d4e-0000-4000-8000-000000000001", "entity_type": "IPv4-Addr", "observable_value": "185.214.151.130",
       "x_opencti_score": 80, "created_at": "2026-11-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z",
       "createdBy": {"name": "CERT-AGID"}, "objectLabel": [{"value": "phishing"}], "objectMarking": [{"definition": "TLP:AMBER"}],
       "indicators": {"edges": [{"node": {"name": "185.214.151.130", "x_opencti_score": 80, "valid_until": "2027-01-01T00:00:00Z"}}]},
       "reports": {"pageInfo": {"globalCount": 3}}}


def ctx(fake_http, routes):
    return Context(config={"url": BASE + "/"}, secrets={"api_token": "t0k"}, http=fake_http(routes))


def test_observable_exact_value_first(fake_http, ok):
    other = dict(OBS, id="x-2", observable_value="185.214.151.1309", x_opencti_score=10)
    body = {"data": {"stixCyberObservables": {"edges": [{"node": other}, {"node": OBS}]}}}
    c = ctx(fake_http, [("POST", BASE + "/graphql", ok(200, body))])
    records = oc.run(c, "observable", {"value": "185.214.151.130"})
    req = c.http.requests[0]
    assert req["headers"]["Authorization"] == "Bearer t0k" and req["json"]["variables"] == {"search": "185.214.151.130", "first": 6}
    r = records[0]
    assert r.id == "185.214.151.130" and r.fields["Score"] == "80/100" and r.fields["Reports"] == "3"
    assert r.fields["Marking"] == "TLP:AMBER" and r.fields["Source"] == "CERT-AGID"
    assert r.url == BASE + "/dashboard/observations/observables/" + OBS["id"]
    assert "Indicators:" in r.text


def test_indicators(fake_http, ok):
    node = {"id": "ind-1", "name": "Phishing domain", "pattern": "[domain-name:value = 'evil.example']", "pattern_type": "stix",
            "x_opencti_score": 70, "killChainPhases": [{"phase_name": "initial-access"}]}
    c = ctx(fake_http, [("POST", BASE + "/graphql", ok(200, {"data": {"indicators": {"edges": [{"node": node}]}}}))])
    [r] = oc.run(c, "indicators", {"value": "evil.example"})
    assert r.fields["Kill chain"] == "initial-access" and r.url == BASE + "/dashboard/observations/indicators/ind-1"


def test_graphql_errors_are_refused_without_details(fake_http, ok):
    c = ctx(fake_http, [("POST", BASE + "/graphql", ok(200, {"errors": [{"message": "secret token t0k"}]}))])
    with pytest.raises(ConnectorError) as e:
        oc.run(c, "observable", {"value": "1.2.3.4"})
    assert "t0k" not in str(e.value) and e.value.public


def test_origins_and_read_posts():
    assert oc.origins({"url": BASE + "/"}) == [BASE]
    assert oc.read_posts({"url": BASE}) == [BASE + "/graphql"]
