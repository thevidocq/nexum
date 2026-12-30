"""VirusTotal connector (read-only): reputation of an IP address, a domain, a file hash or a URL.

API: VirusTotal API v3 with an API key (header x-apikey). Every lookup is one GET and counts against the
key's quota (the public API allows 4 a minute and 500 a day). Links open the VirusTotal web interface.
"""

import base64
import re
from datetime import UTC, datetime
from urllib.parse import quote

from app.connectors.contract import (
    INDICATOR,
    THREAT_INTEL,
    Connector,
    ConnectorError,
    Context,
    Manifest,
    Operation,
    Param,
    Record,
    clip,
    status_error,
)

PRODUCT = "VirusTotal"
API = "https://www.virustotal.com"
GUI = "https://www.virustotal.com/gui"
IPV4 = r"(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)"
IP = IPV4 + r"|[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}"
DOMAIN = r"(?=.{4,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}"
HASH = r"[0-9A-Fa-f]{32}|[0-9A-Fa-f]{40}|[0-9A-Fa-f]{64}"
URL = r"https?://[^\s]{1,2000}"


class VirusTotal(Connector):
    manifest = Manifest(name="virustotal", label=PRODUCT, version="1.0.1", type=THREAT_INTEL, vendor="Google", external=True,
                        description="Reputation of IP addresses, domains, file hashes and URLs from the VirusTotal engines.")
    config_schema = {
        "type": "object",
        "required": ["api_key"],
        "properties": {
            "api_key": {"type": "string", "title": "API key", "secret": True, "maxLength": 128,
                        "description": "VirusTotal API key (account › API key)"},
        },
    }
    operations = (
        Operation("ip_report", "IP address", "Reputation of an IP address: engines that flag it, reputation score, country, owner (AS).",
                  INDICATOR, {"ip": Param("IP address", pattern=IP, max_length=39)}),
        Operation("domain_report", "Domain", "Reputation of a domain: engines that flag it, reputation score, categories, registrar, creation date.",
                  INDICATOR, {"domain": Param("domain name, e.g. example.com", pattern=DOMAIN, max_length=253)}),
        Operation("file_report", "File hash", "Reputation of a file by its MD5, SHA-1 or SHA-256 hash: engines that flag it, threat label, type, names.",
                  INDICATOR, {"hash": Param("MD5, SHA-1 or SHA-256 hash", pattern=HASH, max_length=64)},
                  match={"hash": r"\b(?:[0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[0-9a-fA-F]{32})\b"}),
        Operation("url_report", "URL", "Reputation of a URL already analysed by VirusTotal: engines that flag it, final URL, categories.",
                  INDICATOR, {"url": Param("full URL with http:// or https://", pattern=URL, max_length=2000, identifier=False)}),
    )

    def origins(self, config: dict) -> list[str]:
        return [API]

    def test_connection(self, ctx: Context) -> str:
        self._get(ctx, "/api/v3/ip_addresses/8.8.8.8")
        return "Connected: the API key can read reports"

    def run(self, ctx: Context, operation: str, args: dict) -> list[Record]:
        if operation == "ip_report":
            ip = args["ip"]
            return self._report(ctx, f"/api/v3/ip_addresses/{quote(ip, safe='')}", ip, f"{GUI}/ip-address/{quote(ip, safe='')}", _ip_fields)
        if operation == "domain_report":
            d = args["domain"].lower().rstrip(".")
            return self._report(ctx, f"/api/v3/domains/{quote(d, safe='')}", d, f"{GUI}/domain/{quote(d, safe='')}", _domain_fields)
        if operation == "file_report":
            h = args["hash"].lower()
            return self._report(ctx, f"/api/v3/files/{h}", h, f"{GUI}/file/{h}", _file_fields)
        if operation == "url_report":
            url = args["url"]
            ident = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
            return self._report(ctx, f"/api/v3/urls/{ident}", clip(url, 200), None, _url_fields)
        raise ConnectorError(f"Unknown operation {operation}", retryable=False)

    # --- Requests --------------------------------------------------------------------------

    def _get(self, ctx: Context, path: str) -> dict | None:
        key = ctx.secrets.get("api_key")
        if not key:
            raise ConnectorError("VirusTotal: API key missing", retryable=False, public=True)
        r = ctx.http.request("GET", API + path, headers={"Accept": "application/json", "x-apikey": key})
        if r.status == 404:  # never seen by VirusTotal: nothing found, not a failure
            return None
        if r.status == 429:
            raise ConnectorError("VirusTotal: quota of the API key exhausted, try later", retryable=True, public=True)
        if r.status != 200:
            raise status_error(PRODUCT, r.status)
        body = r.json()
        if not isinstance(body, dict) or not isinstance(body.get("data"), dict):
            raise ConnectorError("VirusTotal returned an unexpected answer")
        return body["data"]

    def _report(self, ctx: Context, path: str, ident: str, url: str | None, fields_of) -> list[Record]:
        data = self._get(ctx, path)
        if data is None:
            return []
        a = data.get("attributes") if isinstance(data.get("attributes"), dict) else {}
        if url is None and re.fullmatch(r"[0-9a-f]{64}", str(data.get("id") or "")):
            url = f"{GUI}/url/{data['id']}"
        fields = {"Detections": _detections(a), "Reputation": clip(a.get("reputation"), 20), **fields_of(a),
                  "Last analysis": _date(a.get("last_analysis_date")), "Tags": clip(", ".join(map(str, a.get("tags") or [])), 200)}
        return [Record(kind=INDICATOR, id=ident, title=_verdict(a), url=url, fields={k: v for k, v in fields.items() if v},
                       updated=_date(a.get("last_modification_date")) or None)]


def _stats(a: dict) -> dict:
    s = a.get("last_analysis_stats")
    return s if isinstance(s, dict) else {}


def _detections(a: dict) -> str:
    s = _stats(a)
    if not s:
        return ""
    total = sum(int(v) for v in s.values() if isinstance(v, int))
    return f"{int(s.get('malicious') or 0)} malicious, {int(s.get('suspicious') or 0)} suspicious of {total} engines"


def _verdict(a: dict) -> str:
    s = _stats(a)
    if int(s.get("malicious") or 0) > 0:
        return "Flagged as malicious"
    if int(s.get("suspicious") or 0) > 0:
        return "Flagged as suspicious"
    return "Not flagged" if s else "No analysis"


def _date(epoch) -> str:
    if not isinstance(epoch, int | float) or epoch <= 0:
        return ""
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _categories(a: dict) -> str:
    c = a.get("categories")
    return clip(", ".join(sorted({str(v) for v in c.values()})), 200) if isinstance(c, dict) else ""


def _ip_fields(a: dict) -> dict:
    owner = " ".join(x for x in (f"AS{a['asn']}" if a.get("asn") else "", clip(a.get("as_owner"), 120)) if x)
    return {"Country": clip(a.get("country"), 10), "Owner": owner, "Network": clip(a.get("network"), 60)}


def _domain_fields(a: dict) -> dict:
    return {"Categories": _categories(a), "Registrar": clip(a.get("registrar"), 120), "Created": _date(a.get("creation_date"))}


def _file_fields(a: dict) -> dict:
    label = (a.get("popular_threat_classification") or {}).get("suggested_threat_label") if isinstance(a.get("popular_threat_classification"), dict) else None
    return {"Threat label": clip(label, 120), "Name": clip(a.get("meaningful_name"), 200), "Type": clip(a.get("type_description"), 80),
            "Size": clip(a.get("size"), 20), "First seen": _date(a.get("first_submission_date")),
            "SHA-256": clip(a.get("sha256"), 64)}


def _url_fields(a: dict) -> dict:
    return {"Final URL": clip(a.get("last_final_url"), 300), "Page title": clip(a.get("title"), 200), "Categories": _categories(a)}


connector = VirusTotal()
