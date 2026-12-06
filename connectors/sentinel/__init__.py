"""Microsoft Sentinel: incidents of one Log Analytics workspace, through the Azure Resource Manager API.

Minimum permission: the *Microsoft Sentinel Reader* role on the workspace (or its resource group),
granted to an Entra ID app registration with a client secret.

API (api-version 2024-03-01):
- token:     POST https://{login}/{tenant}/oauth2/v2.0/token   (client credentials, scope {management}/.default)
- incidents: GET  https://{management}/subscriptions/{sub}/resourceGroups/{rg}/providers/
             Microsoft.OperationalInsights/workspaces/{ws}/providers/Microsoft.SecurityInsights/incidents
             ?$filter=properties/lastModifiedTimeUtc ge {since}&$orderby=properties/lastModifiedTimeUtc asc&$top=…
             paginated with `nextLink`
- entities:  POST …/incidents/{name}/entities
"""

import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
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
    SourceRecord,
)
from app.connectors.http import ConnectorError

API_VERSION = "2024-03-01"
PAGE_SIZE = 100

CLOUDS = {
    "public": ("https://login.microsoftonline.com", "https://management.azure.com"),
    "usgov": ("https://login.microsoftonline.us", "https://management.usgovcloudapi.net"),
    "china": ("https://login.chinacloudapi.cn", "https://management.chinacloudapi.cn"),
}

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
    _token: str | None = None
    _token_exp: float = 0.0

    @property
    def _urls(self) -> tuple[str, str]:
        if self.endpoints:
            return self.endpoints["login"], self.endpoints["management"]
        return CLOUDS[self.config.get("cloud") or "public"]

    @property
    def _workspace(self) -> str:
        c = self.config
        return (f"{self._urls[1]}/subscriptions/{quote(c['subscription_id'])}/resourceGroups/"
                f"{quote(c['resource_group'])}/providers/Microsoft.OperationalInsights/workspaces/"
                f"{quote(c['workspace_name'])}/providers/Microsoft.SecurityInsights")

    async def _auth(self) -> dict[str, str]:
        if self._token is None or time.time() > self._token_exp - 120:
            login, management = self._urls
            body = await self.http.post_json(
                f"{login}/{quote(self.config['tenant_id'])}/oauth2/v2.0/token", operation="token",
                data={"grant_type": "client_credentials", "client_id": self.config["client_id"],
                      "client_secret": self.secrets.get("client_secret", ""), "scope": f"{management}/.default"})
            token = body.get("access_token") if isinstance(body, dict) else None
            if not token:
                raise ConnectorError("invalid_response", "token: no access_token in the response")
            self._token = token
            self._token_exp = time.time() + int(body.get("expires_in", 3600))
        return {"Authorization": f"Bearer {self._token}"}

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
    ),
    source_severities=SEVERITIES,
    endpoints=("login", "management"),
    default_severity_map={"High": "high", "Medium": "medium", "Low": "low", "Informational": "low"},
    factory=SentinelConnector,
    capabilities=Capabilities(),
)
