"""Microsoft Sentinel: incidents of one Log Analytics workspace, through the Azure Resource Manager API.

Minimum permissions, granted to an Entra ID app registration with a client secret, on the workspace (or its
resource group): *Microsoft Sentinel Reader* (incidents), *Log Analytics Reader* (the investigation's queries),
*Microsoft Sentinel Responder* (approved updates: comments and labels).

API (api-version 2024-03-01):
- token:     POST https://{login}/{tenant}/oauth2/v2.0/token   (client credentials, scope {management}/.default)
- incidents: GET  https://{management}/subscriptions/{sub}/resourceGroups/{rg}/providers/
             Microsoft.OperationalInsights/workspaces/{ws}/providers/Microsoft.SecurityInsights/incidents
             ?$filter=properties/lastModifiedTimeUtc ge {since}&$orderby=properties/lastModifiedTimeUtc asc&$top=…
             each page from the last change of the one before (`nextLink` within one instant)
- entities:  POST …/incidents/{name}/entities
- updates:   PUT  …/incidents/{name}/comments/{id}  (the id is Nexum's: a repeated delivery replaces, never adds)
             GET then PUT …/incidents/{name} with the etag, labels added (412 if changed meanwhile: retried later)
- queries:   POST https://{loganalytics}/v1/workspaces/{workspaceId}/query
- schema:    GET  https://{loganalytics}/v1/workspaces/{workspaceId}/metadata, and `Usage` for the tables with data
"""

import base64
import gzip
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

from pydantic import ValidationError

from app.connectors.base import (
    Capabilities,
    Connector,
    ConnectorType,
    Entity,
    FieldSpec,
    InvalidRecord,
    NormalizedAlarm,
    Page,
    QueryResult,
    SourceRecord,
    TableSchema,
)
from app.connectors.http import ConnectorError
from connectors.sentinel import kql

API_VERSION = "2024-03-01"
# How an incident is closed for each outcome of a verdict: classification and reason.
CLASSIFICATIONS = {"true_positive_malicious": ("TruePositive", "SuspiciousActivity"),
                   "true_positive_authorized": ("BenignPositive", "SuspiciousButExpected"),
                   "benign": ("BenignPositive", "SuspiciousButExpected"),
                   "false_positive": ("FalsePositive", "IncorrectAlertLogic")}
PAGE_SIZE = 100

CLOUDS = {
    "public": ("https://login.microsoftonline.com", "https://management.azure.com"),
    "usgov": ("https://login.microsoftonline.us", "https://management.usgovcloudapi.net"),
    "china": ("https://login.chinacloudapi.cn", "https://management.chinacloudapi.cn"),
}
# Log Analytics query API per cloud (workspace queries for the investigation).
LOG_ANALYTICS = {"public": "https://api.loganalytics.io", "usgov": "https://api.loganalytics.us",
                 "china": "https://api.loganalytics.azure.cn"}
PORTAL = {"public": "https://portal.azure.com", "usgov": "https://portal.azure.us", "china": "https://portal.azure.cn"}

SEVERITIES = ("High", "Medium", "Low", "Informational")


def _properties(record: dict[str, Any]) -> dict[str, Any]:
    p = record.get("properties")
    return p if isinstance(p, dict) else {}


def _ts(value: Any) -> datetime | None:
    if not value:
        return None
    if not isinstance(value, str):
        raise InvalidRecord(f"invalid timestamp {value!r}")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise InvalidRecord(f"invalid timestamp {value!r}") from exc


def _modified(record: dict[str, Any]) -> datetime | None:
    """When an incident last changed; None for one that does not say it (it goes to quarantine)."""
    try:
        return _ts(_properties(record).get("lastModifiedTimeUtc"))
    except InvalidRecord:
        return None


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def entity_of(e: dict[str, Any]) -> Entity | None:
    kind = str(e.get("kind") or "")
    p = _properties(e)
    friendly = p.get("friendlyName")
    value: str | None
    if kind == "Account":
        if p.get("accountName") and p.get("upnSuffix"):
            value = f"{p['accountName']}@{p['upnSuffix']}"
        elif p.get("accountName") and p.get("ntDomain"):
            value = f"{p['ntDomain']}\\{p['accountName']}"
        else:
            value = p.get("accountName") or friendly
        typ = "account"
    elif kind == "Host":
        host = p.get("hostName") or p.get("netBiosName")
        value = f"{host}.{p['dnsDomain']}" if host and p.get("dnsDomain") else host or friendly
        typ = "host"
    elif kind == "Ip":
        value, typ = p.get("address") or friendly, "ip"
    elif kind == "FileHash":
        value, typ = p.get("hashValue") or friendly, "file_hash"
    elif kind == "Url":
        value, typ = p.get("url") or friendly, "url"
    else:
        value, typ = friendly, kind.lower()[:32] or "other"
    if not value:
        return None
    details = {k: v for k, v in {"kind": kind, "algorithm": p.get("algorithm"), "friendly_name": friendly}.items() if v}
    return Entity(type=typ, value=str(value)[:1000], details=details or None)


class SentinelConnector(Connector):
    _tokens: dict[str, tuple[str, float]]

    @property
    def _urls(self) -> tuple[str, str]:
        if self.endpoints:
            return self.endpoints["login"], self.endpoints["management"]
        return CLOUDS[self.config.get("cloud") or "public"]

    @property
    def _log_analytics(self) -> str:
        if self.endpoints:
            return self.endpoints["loganalytics"]
        return LOG_ANALYTICS[self.config.get("cloud") or "public"]

    @property
    def _workspace(self) -> str:
        c = self.config
        return (f"{self._urls[1]}/subscriptions/{quote(c['subscription_id'])}/resourceGroups/"
                f"{quote(c['resource_group'])}/providers/Microsoft.OperationalInsights/workspaces/"
                f"{quote(c['workspace_name'])}/providers/Microsoft.SecurityInsights")

    async def _auth(self, resource: str | None = None) -> dict[str, str]:
        """A bearer token for the management API, or for another resource (the Log Analytics query API)."""
        resource = resource or self._urls[1]
        if not hasattr(self, "_tokens"):
            self._tokens = {}
        token, exp = self._tokens.get(resource, (None, 0.0))
        if token is None or time.time() > exp - 120:
            login, _ = self._urls
            body = await self.http.post_json(
                f"{login}/{quote(self.config['tenant_id'])}/oauth2/v2.0/token", operation="token",
                data={"grant_type": "client_credentials", "client_id": self.config["client_id"],
                      "client_secret": self.secrets.get("client_secret", ""), "scope": f"{resource}/.default"})
            token = body.get("access_token") if isinstance(body, dict) else None
            if not token:
                raise ConnectorError("invalid_response", "token: no access_token in the response")
            self._tokens[resource] = (token, time.time() + int(body.get("expires_in") or 3600))
        return {"Authorization": f"Bearer {token}"}

    async def test(self) -> None:
        await self.http.get_json(f"{self._workspace}/incidents", operation="list_incidents",
                                 params={"api-version": API_VERSION, "$top": "1"}, headers=await self._auth())

    async def fetch(self, since: datetime) -> AsyncIterator[Page]:
        # Each page asks for what changed from the last change read, and not for the source's next page: an incident
        # changed while the pages are read moves to the end of the order, and a page counted by position would then
        # skip the one that took its place. `nextLink` is followed only where the time cannot tell the pages apart.
        url, start = f"{self._workspace}/incidents", _iso(since)
        params = self._changed_since(start)
        cursor: datetime | None = None
        seen: set[tuple[Any, Any]] = set()  # of the page before: the incidents of its last instant come again
        while True:
            body = await self.http.get_json(url, operation="list_incidents", params=params, headers=await self._auth())
            if not isinstance(body, dict) or not isinstance(body.get("value"), list):
                raise ConnectorError("invalid_response", "list_incidents: missing 'value'")
            records = [r for r in body["value"] if isinstance(r, dict)]
            times = [t for t in map(_modified, records) if t]
            cursor = max([*times, *([cursor] if cursor else [])], default=None)
            keys = [(str(r.get("name")), str(_modified(r))) for r in records]
            yield Page(records=[r for r, k in zip(records, keys, strict=True) if k not in seen],
                       cursor=_iso(cursor) if cursor else None)
            seen = set(keys)
            following = body.get("nextLink")
            if not following:
                return
            if not str(following).startswith(self._urls[1] + "/"):
                raise ConnectorError("invalid_response", "list_incidents: nextLink points to another host")
            if times and times == sorted(times) and _iso(times[-1]) > start:
                url, start = f"{self._workspace}/incidents", _iso(times[-1])
                params = self._changed_since(start)
            else:
                url, params = str(following), None  # it already carries every parameter

    @staticmethod
    def _changed_since(start: str) -> dict[str, str]:
        return {"api-version": API_VERSION, "$filter": f"properties/lastModifiedTimeUtc ge {start}",
                "$orderby": "properties/lastModifiedTimeUtc asc", "$top": str(PAGE_SIZE)}

    def identify(self, record: dict[str, Any]) -> SourceRecord:
        name = record.get("name")
        if not isinstance(name, str) or not name:
            raise InvalidRecord("incident without 'name'")
        return SourceRecord(external_id=name, updated_at=_ts(_properties(record).get("lastModifiedTimeUtc")))

    async def enrich(self, record: dict[str, Any]) -> dict[str, Any]:
        body = await self.http.post_json(f"{self._workspace}/incidents/{quote(record['name'])}/entities",
                                         operation="list_entities", params={"api-version": API_VERSION},
                                         headers=await self._auth(), json={})
        entities = body.get("entities") if isinstance(body, dict) else None
        return {**record, "_entities": entities if isinstance(entities, list) else []}

    def normalize(self, record: dict[str, Any]) -> NormalizedAlarm:
        p = record.get("properties")
        if not isinstance(p, dict):
            raise InvalidRecord("incident without 'properties'")
        extra = p.get("additionalData") or {}
        updated = _ts(p.get("lastModifiedTimeUtc"))
        if updated is None:
            raise InvalidRecord("incident without 'lastModifiedTimeUtc'")
        severity = p.get("severity")
        if severity not in SEVERITIES:
            raise InvalidRecord(f"unknown severity {severity!r}")
        entities = [e for e in (entity_of(x) for x in record.get("_entities", []) if isinstance(x, dict)) if e]
        raw = {k: v for k, v in record.items() if k != "_entities"}
        raw["entities"] = record.get("_entities", [])
        try:
            return NormalizedAlarm(
                external_id=record["name"],
                external_ref=f"#{p['incidentNumber']}" if p.get("incidentNumber") is not None else None,
                external_url=p.get("incidentUrl"),
                title=(p.get("title") or "").strip()[:500] or "(untitled)",
                description=p.get("description"),
                source_severity=severity,
                source_status=p.get("status"),
                source_closed=p.get("status") == "Closed",
                mitre_tactics=[str(t) for t in extra.get("tactics") or []][:20],
                products=[str(x) for x in extra.get("alertProductNames") or []][:20],
                entities=entities[:200],
                first_event_at=_ts(p.get("firstActivityTimeUtc")),
                last_event_at=_ts(p.get("lastActivityTimeUtc")),
                source_created_at=_ts(p.get("createdTimeUtc")),
                source_updated_at=updated,
                raw=raw,
            )
        except ValidationError as exc:
            raise InvalidRecord(str(exc)[:500]) from exc


    async def update_incident(self, external_id: str, *, comment: str | None, comment_id: str,
                              labels: list[str], close: str | None = None, outcome: str | None = None) -> None:
        url = f"{self._workspace}/incidents/{quote(external_id)}"
        params = {"api-version": API_VERSION}
        if labels or close:
            current = await self.http.get_json(url, operation="get_incident", params=params, headers=await self._auth())
            props = current.get("properties") if isinstance(current, dict) else None
            if not isinstance(props, dict):
                raise ConnectorError("invalid_response", "get_incident: missing 'properties'")
            have = [x for x in props.get("labels") or [] if isinstance(x, dict) and x.get("labelName")]
            names = {x["labelName"] for x in have}
            new = [{"labelName": x, "labelType": "User"} for x in labels if x not in names]
            closing = bool(close) and props.get("status") != "Closed"
            if new or closing:
                body = {"etag": current.get("etag"), "properties": {
                    k: props[k] for k in ("title", "severity", "status", "classification", "classificationReason",
                                          "classificationComment", "owner", "description") if props.get(k) is not None}
                    | {"labels": [{"labelName": x["labelName"], "labelType": x.get("labelType", "User")} for x in have] + new}}
                if closing:
                    # A duplicate: Sentinel has no such classification; Undetermined, with the reason in the comment.
                    classification, reason = CLASSIFICATIONS.get(outcome or "", ("Undetermined", None))
                    body["properties"].pop("classificationReason", None)
                    body["properties"] |= {"status": "Closed", "classification": classification,
                                           "classificationComment": close[:1000],
                                           **({"classificationReason": reason} if reason else {})}
                await self.http.put_json(url, operation="update_incident", params=params, json=body,
                                         headers=await self._auth())
        if comment:
            await self.http.put_json(f"{url}/comments/{quote(comment_id)}", operation="add_comment", params=params,
                                     json={"properties": {"message": comment[:30000]}}, headers=await self._auth())

    async def schema(self) -> list[TableSchema]:
        """The workspace's tables and columns (metadata API), and which received data in the last 30 days
        (the `Usage` table)."""
        workspace_id = self._workspace_id()
        body = await self.http.get_json(f"{self._log_analytics}/v1/workspaces/{quote(workspace_id)}/metadata",
                                        operation="metadata", headers=await self._auth(self._log_analytics))
        tables = body.get("tables") if isinstance(body, dict) else None
        if not isinstance(tables, list):
            raise ConnectorError("invalid_response", "metadata: no tables in the response")
        end = datetime.now(UTC)
        usage = await self.query("Usage\n| where TimeGenerated > ago(30d)\n| distinct DataType",
                                 end - timedelta(days=30), end, 2000)
        with_data = {str(r[0]) for r in usage.rows if r}
        out: dict[str, TableSchema] = {}
        for t in tables:
            name = t.get("name") if isinstance(t, dict) else None
            if not name or name in out:
                continue
            cols = [(str(c.get("name")), str(c.get("type") or "string")) for c in t.get("columns") or []
                    if isinstance(c, dict) and c.get("name")]
            out[name] = TableSchema(name=name, columns=cols[:500], has_data=name in with_data)
        return sorted(out.values(), key=lambda x: x.name)

    def query_tables(self, text: str) -> list[str]:
        return kql_tables(text)

    def relative_time(self, text: str) -> str | None:
        return kql.relative_time(text)

    def _workspace_id(self) -> str:
        workspace_id = self.config.get("workspace_id") or (self.config["workspace_name"] if self.endpoints else None)
        if not workspace_id:
            raise ConnectorError("configuration", "the Log Analytics workspace ID is not set")
        return workspace_id

    async def query(self, text: str, start: datetime, end: datetime, max_rows: int) -> QueryResult:
        """One KQL query on the workspace through the Log Analytics query API (`workspace_id`: the workspace's
        GUID, *Workspace ID* in the Azure portal). The connector's app needs *Log Analytics Reader* on it."""
        workspace_id = self._workspace_id()
        body = await self.http.post_json(
            f"{self._log_analytics}/v1/workspaces/{quote(workspace_id)}/query", operation="query",
            headers=await self._auth(self._log_analytics),
            json={"query": f"{kql.runnable(text).rstrip()}\n| take {max_rows + 1}", "timespan": f"{_iso(start)}/{_iso(end)}"})
        tables = body.get("tables") if isinstance(body, dict) else None
        if not tables:
            raise ConnectorError("invalid_response", "query: no tables in the response")
        columns = [c.get("name", "") for c in tables[0].get("columns", [])]
        rows = tables[0].get("rows", [])
        return QueryResult(columns=columns, rows=rows[:max_rows],
                           # With "PartialError" the service stopped before the end: these are not all the rows.
                           truncated=len(rows) > max_rows or bool(body.get("error")),
                           open_url=None if self.endpoints else self._portal_link(text, start, end))

    def _portal_link(self, text: str, start: datetime, end: datetime) -> str:
        """The query in the Azure portal's Logs blade (share-link format: gzip, then base64)."""
        c = self.config
        resource = (f"/subscriptions/{c['subscription_id']}/resourceGroups/{c['resource_group']}/providers/"
                    f"Microsoft.OperationalInsights/workspaces/{c['workspace_name']}")
        q = base64.b64encode(gzip.compress(text.encode())).decode()
        portal = PORTAL[c.get("cloud") or "public"]
        return (f"{portal}/#@{quote(c['tenant_id'])}/blade/Microsoft_Azure_Monitoring_Logs/LogsBlade/resourceId/"
                f"{quote(resource, safe='')}/source/LogsBlade.AnalyticsShareLinkToQuery/q/{quote(q, safe='')}/"
                f"timespan/{quote(_iso(start) + '/' + _iso(end), safe='')}")


def kql_tables(text: str) -> list[str]:
    """Tables read by a KQL query; refuses anything but a read of the workspace's own tables (`kql.tables`)."""
    return kql.tables(text)


PLUGIN = ConnectorType(
    type_id="sentinel",
    category="siem",
    fields=(
        # The secret is sent to the cloud's login host, for this Entra tenant: changing either asks for it again.
        FieldSpec("cloud", "select", options=tuple(CLOUDS), default="public", binds_secrets=True),
        FieldSpec("tenant_id", max_length=64, binds_secrets=True),
        FieldSpec("client_id", max_length=64),
        FieldSpec("client_secret", "secret", max_length=500),
        FieldSpec("subscription_id", max_length=64),
        FieldSpec("resource_group", max_length=90),
        FieldSpec("workspace_name", max_length=63),
        FieldSpec("workspace_id", required=False, max_length=64),
    ),
    source_severities=SEVERITIES,
    endpoints=("login", "management", "loganalytics"),
    simulator_key="workspace_name",
    default_severity_map={"High": "high", "Medium": "medium", "Low": "low", "Informational": "low"},
    factory=SentinelConnector,
    capabilities=Capabilities(query_language="kql", query_example='<table> | where <column> == "value" | take 50',
                              push_comment=True, push_labels=True, push_close=True),
)
