"""A fake Azure endpoint for Sentinel connector tests (httpx.MockTransport).

Serves the token endpoint, the incidents list with nextLink pagination and $filter on lastModifiedTimeUtc,
and the entities call. Behaviour can be changed per test (status codes, Retry-After, malformed records).
"""

import json
from datetime import UTC, datetime, timedelta

import httpx

MGMT = "https://management.azure.com"
WS = (f"{MGMT}/subscriptions/sub/resourceGroups/rg/providers/Microsoft.OperationalInsights/workspaces/ws/"
      "providers/Microsoft.SecurityInsights")


def ts(minutes_ago: float) -> str:
    return (datetime.now(UTC) - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def incident(name: str, number: int, *, title: str = "Impossible travel activity", severity: str = "High",
             status: str = "New", modified_ago: float = 5, created_ago: float = 6) -> dict:
    return {
        "id": f"{WS}/Incidents/{name}", "name": name, "type": "Microsoft.SecurityInsights/Incidents", "etag": "x",
        "properties": {
            "title": title, "description": "Sign-in from two distant locations.", "severity": severity,
            "status": status, "incidentNumber": number,
            "incidentUrl": f"https://portal.azure.com/#asset/Microsoft_Azure_Security_Insights/Incident{WS}/Incidents/{name}",
            "createdTimeUtc": ts(created_ago), "lastModifiedTimeUtc": ts(modified_ago),
            "firstActivityTimeUtc": ts(created_ago + 10), "lastActivityTimeUtc": ts(created_ago + 2),
            "additionalData": {"alertsCount": 1, "tactics": ["InitialAccess"],
                               "alertProductNames": ["Azure AD Identity Protection"]},
            "labels": [], "relatedAnalyticRuleIds": [],
        },
    }


ENTITIES = [
    {"kind": "Account", "properties": {"accountName": "admin", "upnSuffix": "bancaorizzonte.it", "friendlyName": "admin"}},
    {"kind": "Ip", "properties": {"address": "102.89.0.1", "friendlyName": "102.89.0.1"}},
    {"kind": "Host", "properties": {"hostName": "dc01", "dnsDomain": "corp.local"}},
    {"kind": "FileHash", "properties": {"hashValue": "abc123", "algorithm": "SHA256"}},
]


class FakeAzure:
    def __init__(self, incidents: list[dict], page_size: int = 2):
        self.incidents = incidents
        self.page_size = page_size
        self.calls: list[str] = []
        self.fail_list_with: list[httpx.Response] = []  # responses returned before the real list
        self.token_status = 200
        self.entities = ENTITIES

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(f"{request.method} {request.url.path}")
        if "oauth2/v2.0/token" in url:
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_client"})
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600, "token_type": "Bearer"})
        if request.url.path.endswith("/entities"):
            return httpx.Response(200, json={"entities": self.entities, "metaData": []})
        if request.url.path.endswith("/incidents"):
            if self.fail_list_with:
                return self.fail_list_with.pop(0)
            params = request.url.params
            since = None
            flt = params.get("$filter")
            if flt:
                since = datetime.fromisoformat(flt.split(" ge ")[1].replace("Z", "+00:00"))
            items = sorted(self.incidents, key=lambda i: i["properties"]["lastModifiedTimeUtc"])
            if since:
                items = [i for i in items
                         if datetime.fromisoformat(i["properties"]["lastModifiedTimeUtc"].replace("Z", "+00:00")) >= since]
            skip = int(params.get("$skipToken") or 0)
            top = min(int(params.get("$top") or 100), self.page_size)
            page = items[skip:skip + top]
            body: dict = {"value": page}
            if skip + top < len(items):
                body["nextLink"] = f"{WS}/incidents?api-version=2024-03-01&$skipToken={skip + top}" + (
                    f"&$filter={flt}" if flt else "")
            return httpx.Response(200, content=json.dumps(body), headers={"content-type": "application/json"})
        return httpx.Response(404, json={"error": {"code": "NotFound"}})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
