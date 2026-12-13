"""Microsoft Sentinel: incidents of one Log Analytics workspace, through the Azure Resource Manager API.

Minimum permissions, granted to an Entra ID app registration with a client secret, on the workspace (or its
resource group): *Microsoft Sentinel Reader* (incidents), *Log Analytics Reader* (the investigation's queries),
*Microsoft Sentinel Responder* (approved updates: comments and labels).

API (api-version 2024-03-01):
- token:     POST https://{login}/{tenant}/oauth2/v2.0/token   (client credentials, scope {management}/.default)
- incidents: GET  https://{management}/subscriptions/{sub}/resourceGroups/{rg}/providers/
             Microsoft.OperationalInsights/workspaces/{ws}/providers/Microsoft.SecurityInsights/incidents
             ?$filter=properties/lastModifiedTimeUtc ge {since}&$orderby=properties/lastModifiedTimeUtc asc&$top=…
             paginated with `nextLink`
- entities:  POST …/incidents/{name}/entities
- updates:   PUT  …/incidents/{name}/comments/{id}  (the id is Nexum's: a repeated delivery replaces, never adds)
             GET then PUT …/incidents/{name} with the etag, labels added (412 if changed meanwhile: retried later)
- queries:   POST https://{loganalytics}/v1/workspaces/{workspaceId}/query
- schema:    GET  https://{loganalytics}/v1/workspaces/{workspaceId}/metadata, and `Usage` for the tables with data
"""

import base64
import gzip
import re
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
    InvalidQuery,
    InvalidRecord,
    NormalizedAlarm,
    Page,
    QueryResult,
    SourceRecord,
    TableSchema,
)
from app.connectors.http import ConnectorError

API_VERSION = "2024-03-01"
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


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError as exc:
        raise InvalidRecord(f"invalid timestamp {value!r}") from exc


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def entity_of(e: dict[str, Any]) -> Entity | None:
    kind = str(e.get("kind") or "")
    p = e.get("properties") or {}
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
            self._tokens[resource] = (token, time.time() + int(body.get("expires_in", 3600)))
        return {"Authorization": f"Bearer {token}"}

    async def test(self) -> None:
        await self.http.get_json(f"{self._workspace}/incidents", operation="list_incidents",
                                 params={"api-version": API_VERSION, "$top": "1"}, headers=await self._auth())

    async def fetch(self, since: datetime) -> AsyncIterator[Page]:
        params: dict[str, str] | None = {
            "api-version": API_VERSION,
            "$filter": f"properties/lastModifiedTimeUtc ge {_iso(since)}",
            "$orderby": "properties/lastModifiedTimeUtc asc",
            "$top": str(PAGE_SIZE),
        }
        url: str | None = f"{self._workspace}/incidents"
        cursor: datetime | None = None
        while url:
            body = await self.http.get_json(url, operation="list_incidents", params=params, headers=await self._auth())
            if not isinstance(body, dict) or not isinstance(body.get("value"), list):
                raise ConnectorError("invalid_response", "list_incidents: missing 'value'")
            records = [r for r in body["value"] if isinstance(r, dict)]
            for r in records:
                try:
                    ts = _ts((r.get("properties") or {}).get("lastModifiedTimeUtc"))
                except InvalidRecord:
                    ts = None
                if ts and (cursor is None or ts > cursor):
                    cursor = ts
            yield Page(records=records, cursor=_iso(cursor) if cursor else None)
            url = body.get("nextLink")
            params = None  # nextLink already carries every parameter
            if url and not url.startswith(self._urls[1] + "/"):
                raise ConnectorError("invalid_response", "list_incidents: nextLink points to another host")

    def identify(self, record: dict[str, Any]) -> SourceRecord:
        name = record.get("name")
        if not isinstance(name, str) or not name:
            raise InvalidRecord("incident without 'name'")
        return SourceRecord(external_id=name, updated_at=_ts((record.get("properties") or {}).get("lastModifiedTimeUtc")))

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
                              labels: list[str], close: str | None = None) -> None:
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
                    body["properties"] |= {"status": "Closed", "classification": "Undetermined",
                                           "classificationComment": close[:1000]}
                    body["properties"].pop("classificationReason", None)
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
            json={"query": f"{text.rstrip()}\n| take {max_rows + 1}", "timespan": f"{_iso(start)}/{_iso(end)}"})
        tables = body.get("tables") if isinstance(body, dict) else None
        if not tables:
            raise ConnectorError("invalid_response", "query: no tables in the response")
        columns = [c.get("name", "") for c in tables[0].get("columns", [])]
        rows = tables[0].get("rows", [])
        return QueryResult(columns=columns, rows=rows[:max_rows], truncated=len(rows) > max_rows,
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


# KQL that is not a plain read of this workspace: control commands, calls out, other workspaces or clusters.
_KQL_FORBIDDEN = re.compile(r"(?im)^\s*\.|\b(externaldata|evaluate|http_request|http_request_post|workspace|"
                            r"app|resource|cluster|database|adx)\s*\(|\bexternaldata\b|\bevaluate\b")
_KQL_SOURCES = re.compile(r"\b(?:union|join|lookup)\b(?:\s+(?:kind|withsource)\s*=\s*\w+)*\s*\(?\s*([A-Za-z_]\w*)")


def kql_tables(text: str) -> list[str]:
    """Tables read by a KQL query; refuses anything but a read of the workspace's own tables."""
    body = "\n".join(line.split("//", 1)[0] for line in text.splitlines()).strip()
    if not body:
        raise InvalidQuery("The query is empty.")
    if _KQL_FORBIDDEN.search(body):
        raise InvalidQuery("Only queries on the workspace's own tables are allowed (no commands, plugins or "
                           "other workspaces).")
    head = re.match(r"([A-Za-z_]\w*)", body)
    if not head or head.group(1) in ("let", "set", "declare", "print", "range", "datatable"):
        raise InvalidQuery("The query must start with a table.")
    rest = body[head.end():].lstrip()
    if head.group(1) != "union" and rest and not rest.startswith("|"):
        # A KQL query is a table and its operators after "|": anything else after the first word (SQL's
        # "SELECT a, b FROM T", a sentence) is not KQL, and saying "table 'select' not in this source" would mislead.
        raise InvalidQuery(f"Not a KQL query: '{head.group(1)} {rest[:30]}…' is not KQL. A KQL query starts with "
                           "a table name and continues with operators after '|'. Write the query in KQL, not SQL.")
    tables = [head.group(1)]
    for m in _KQL_SOURCES.finditer(body):
        tables.append(m.group(1))
    union = re.search(r"\bunion\b([^|]*)", body)
    if union:
        tables += re.findall(r"\b([A-Za-z_]\w*)\b", re.sub(r"\w+\s*=\s*\w+", "", union.group(1)))
    return sorted({t for t in tables if t not in ("union", "join", "lookup", "kind", "withsource")})


PLUGIN = ConnectorType(
    type_id="sentinel",
    category="siem",
    fields=(
        FieldSpec("cloud", "select", options=tuple(CLOUDS), default="public"),
        FieldSpec("tenant_id", max_length=64),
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
    capabilities=Capabilities(query_language="kql", push_comment=True, push_labels=True, push_close=True),
)
