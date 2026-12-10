import base64

import pytest

from app.connectors.contract import ConnectorError, Context
from mentis_virustotal import connector as vt

API = "https://www.virustotal.com/api/v3"
STATS = {"malicious": 5, "suspicious": 1, "harmless": 60, "undetected": 28}


def ctx(fake_http, routes):
    return Context(config={}, secrets={"api_key": "k3y"}, http=fake_http(routes))


def test_ip_report(fake_http, ok):
    body = {"data": {"id": "185.214.151.130", "attributes": {"last_analysis_stats": STATS, "reputation": -12, "country": "NL",
                                                              "asn": 64512, "as_owner": "Example Hosting", "last_analysis_date": 1765000000, "tags": ["vpn"]}}}
    c = ctx(fake_http, [("GET", API + "/ip_addresses/185.214.151.130", ok(200, body))])
    [r] = vt.run(c, "ip_report", {"ip": "185.214.151.130"})
    assert c.http.requests[0]["headers"]["x-apikey"] == "k3y"
    assert r.title == "Flagged as malicious"
    assert r.fields["Detections"] == "5 malicious, 1 suspicious of 94 engines"
    assert r.fields["Owner"] == "AS64512 Example Hosting"
    assert r.fields["Tags"] == "vpn"
    assert r.url == "https://www.virustotal.com/gui/ip-address/185.214.151.130"


def test_file_report_by_hash_match(fake_http, ok):
    h = "a" * 64
    body = {"data": {"id": h, "attributes": {"last_analysis_stats": {"malicious": 0, "undetected": 70}, "meaningful_name": "invoice.pdf",
                                             "popular_threat_classification": {"suggested_threat_label": "trojan.x"}}}}
    c = ctx(fake_http, [("GET", API + "/files/" + h, ok(200, body))])
    [r] = vt.run(c, "file_report", {"hash": h.upper()})
    assert r.title == "Not flagged" and r.fields["Threat label"] == "trojan.x"
    import re
    assert re.search(vt.operation("file_report").match["hash"], f"hash {h} seen")


def test_url_report_uses_url_id_and_links_gui(fake_http, ok):
    url = "https://login.example.net/x?a=1"
    ident = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    body = {"data": {"id": "b" * 64, "attributes": {"last_analysis_stats": {"suspicious": 2, "harmless": 10}, "last_final_url": url}}}
    c = ctx(fake_http, [("GET", API + "/urls/" + ident, ok(200, body))])
    [r] = vt.run(c, "url_report", {"url": url})
    assert r.title == "Flagged as suspicious" and r.url == "https://www.virustotal.com/gui/url/" + "b" * 64


def test_not_found_is_empty_and_quota_is_public(fake_http, ok):
    c = ctx(fake_http, [("GET", API + "/domains/unknown.example", ok(404, {"error": {"code": "NotFoundError"}})),
                        ("GET", API + "/domains/busy.example", ok(429, {}))])
    assert vt.run(c, "domain_report", {"domain": "Unknown.Example."}) == []
    with pytest.raises(ConnectorError) as e:
        vt.run(c, "domain_report", {"domain": "busy.example"})
    assert e.value.public and e.value.retryable


def test_origins_and_no_key(fake_http, ok):
    assert vt.origins({}) == ["https://www.virustotal.com"]
    with pytest.raises(ConnectorError):
        vt.run(Context(config={}, secrets={}, http=fake_http([])), "ip_report", {"ip": "1.1.1.1"})
