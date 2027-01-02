"""Google Security Operations (Chronicle): cases of one SecOps instance, through the Chronicle API (v1).

Minimum permissions, for a Google Cloud service account with a JSON key, on the SecOps project: the predefined role
*Chronicle API Viewer* (cases, involved entities, UDM search) plus `chronicle.caseComments.update` and
`chronicle.cases.update` for the approved updates (e.g. *Chronicle SOAR Admin*, or a custom role with the two
permissions). The cases API needs SOAR on a customer-managed project with the Chronicle API enabled.

API (https://{region}-chronicle.googleapis.com/v1/projects/{project}/locations/{region}/instances/{customer_id}):
- token:     POST {token_uri}  JWT bearer grant (RFC 7523) signed with the service account key, scope cloud-platform
- cases:     GET  …/cases?pageSize=…&pageToken=…  newest created first; the cases created in the last 30 days are
             read, those changed since the cursor (`updateTime`) kept, oldest change first
- entities:  GET  …/cases/{case}/caseAlerts/-/involvedEntities  (the entities of all the case's alerts)
- updates:   GET  …/cases/{case}/caseComments, then POST the comment unless one ends with its Nexum reference;
             POST …/cases:executeBulkClose (reason by the outcome, the reason as root cause)
- queries:   GET  …:udmSearch?query=…&timeRange.startTime=…&timeRange.endTime=…&limit=…
- schema:    UDM searches over the last day, then over 30 for the types still missing: the event types with data, and their fields
"""

import re
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

from app.connectors.base import (
    Capabilities,
    Connector,
    ConnectorType,
    FieldSpec,
    InvalidRecord,
    NormalizedAlarm,
    Page,
    QueryResult,
    SourceRecord,
    TableSchema,
    plain_text,
)
from app.connectors.http import ConnectorError
from connectors.secops import auth, cases, udm

PAGE_SIZE = 100
HISTORY_DAYS = 30
SCHEMA_SAMPLE = 2000
SCHEMA_DAYS = 30
SCHEMA_SEARCHES = 20  # at most, for the event types that the last day does not show


def _rfc3339(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class SecOpsConnector(Connector):
    _token: tuple[str, float] | None = None

    @property
    def _region(self) -> str:
        return str(self.config.get("region") or "us").strip()

    @property
    def _instance(self) -> str:
        c = self.config
        return (f"projects/{quote(str(c['project_id']))}/locations/{quote(self._region)}/instances/"
                f"{quote(str(c['customer_id']))}")

    @property
    def _api(self) -> str:
        base = self.endpoints["api"] if self.endpoints else f"https://{self._region}-chronicle.googleapis.com"
        return f"{base.rstrip('/')}/v1/{self._instance}"

    async def _auth(self) -> dict[str, str]:
        if self._token is None or time.time() > self._token[1] - 120:
            account = auth.service_account(self.secrets.get("service_account_json", ""))
            token_uri = self.endpoints["oauth"] if self.endpoints else account["token_uri"]
            body = await self.http.post_json(token_uri, operation="token",
                                             data={"grant_type": auth.GRANT,
                                                   "assertion": auth.assertion(account, account["token_uri"])})
            token = body.get("access_token") if isinstance(body, dict) else None
            if not token:
                raise ConnectorError("invalid_response", "token: no access_token in the response")
            self._token = (token, time.time() + int(body.get("expires_in") or 3600))
        return {"Authorization": f"Bearer {self._token[0]}"}

    async def test(self) -> None:
        await self.http.get_json(f"{self._api}/cases", operation="list_cases", params={"pageSize": "1"},
                                 headers=await self._auth())

    async def fetch(self, since: datetime) -> AsyncIterator[Page]:
        """The cases changed since `since`. The API lists cases by creation, newest first, and cannot filter by
        change time: the cases created in the last 30 days (or since `since`, if earlier) are read and those changed
        since `since` kept, then given oldest change first. The cursor never passes the start of the reading: a case
        created or changed while the list is read, on a page already gone by, is found by the next one."""
        began = datetime.now(UTC)
        oldest = min(since, datetime.now(UTC) - timedelta(days=HISTORY_DAYS))
        changed: dict[str, tuple[datetime, dict[str, Any]]] = {}  # by name: a new case moves the others down a place
        token: str | None = None
        while True:
            params = {"pageSize": str(PAGE_SIZE)}
            if token:
                params["pageToken"] = token
            body = await self.http.get_json(f"{self._api}/cases", operation="list_cases", params=params,
                                            headers=await self._auth())
            if not isinstance(body, dict):
                raise ConnectorError("invalid_response", "list_cases: not an object")
            page = [r for r in body.get("cases") or [] if isinstance(r, dict)]
            done = False
            for r in page:
                try:
                    created, updated = cases.ms(r.get("createTime")), cases.ms(r.get("updateTime"))
                except InvalidRecord:
                    created = updated = None
                if created and created < oldest:
                    done = True
                    continue
                if updated is None or updated >= since:
                    changed[str(r.get("name") or f"unnamed {len(changed)}")] = (updated or since, r)
            token = body.get("nextPageToken")
            if done or not token or not page:
                break
        ordered = sorted(changed.values(), key=lambda x: x[0])
        for i in range(0, len(ordered), PAGE_SIZE):
            chunk = ordered[i:i + PAGE_SIZE]
            yield Page(records=[r for _, r in chunk], cursor=_rfc3339(min(chunk[-1][0], began)))

    def identify(self, record: dict[str, Any]) -> SourceRecord:
        return SourceRecord(external_id=cases.case_id(record), updated_at=cases.ms(record.get("updateTime")))

    async def enrich(self, record: dict[str, Any]) -> dict[str, Any]:
        """The entities of the case's alerts."""
        body = await self.http.get_json(
            f"{self._api}/cases/{quote(cases.case_id(record))}/caseAlerts/-/involvedEntities",
            operation="list_entities", params={"pageSize": "200"}, headers=await self._auth())
        items = body.get("involvedEntities") if isinstance(body, dict) else None
        return {**record, "_entities": items if isinstance(items, list) else []}

    def normalize(self, record: dict[str, Any]) -> NormalizedAlarm:
        return cases.normalize(record, self.config.get("console_url"))

    async def update_incident(self, external_id: str, *, comment: str | None, comment_id: str,
                              labels: list[str], close: str | None = None, outcome: str | None = None) -> None:
        """A case comment (ending with its Nexum reference, so a repeated delivery is recognized) and, with `close`,
        the case closed. Tags are not written."""
        case = f"{self._api}/cases/{quote(external_id)}"
        marker = f"[nexum:{comment_id}]"
        if comment and not await self._has_comment(case, marker):
            await self.http.post_json(f"{case}/caseComments", operation="add_comment", once=True,
                                      json={"comment": f"{plain_text(comment)[:9000]}\n\n{marker}"}, headers=await self._auth())
        if close:
            current = await self.http.get_json(case, operation="get_case", headers=await self._auth())
            if isinstance(current, dict) and current.get("status") == "CLOSED":
                return
            try:
                number = int(external_id)
            except ValueError as exc:
                raise ConnectorError("invalid_response", f"case id {external_id!r} is not a number") from exc
            await self.http.post_json(f"{self._api}/cases:executeBulkClose", operation="close_case", once=True,
                                      json={"casesIds": [number], "closeReason": "MALICIOUS" if outcome == "true_positive_malicious"
                                            else "NOT_MALICIOUS",
                                            "rootCause": close[:500], "closeComment": f"{close[:9000]}\n\n{marker}"},
                                      headers=await self._auth())

    async def _has_comment(self, case: str, marker: str) -> bool:
        token: str | None = None
        while True:
            params = {"pageSize": "200"} | ({"pageToken": token} if token else {})
            body = await self.http.get_json(f"{case}/caseComments", operation="list_comments", params=params,
                                            headers=await self._auth())
            items = body.get("caseComments") if isinstance(body, dict) else None
            if any(isinstance(c, dict) and marker in str(c.get("comment") or "") for c in items or []):
                return True
            token = body.get("nextPageToken") if isinstance(body, dict) else None
            if not token:
                return False

    def query_tables(self, text: str) -> list[str]:
        return udm.event_types(text)

    def relative_time(self, text: str) -> str | None:
        return udm.relative_time(text)

    async def query(self, text: str, start: datetime, end: datetime, max_rows: int) -> QueryResult:
        body = await self._udm_search(text, start, end, max_rows + 1)
        events = [e for e in body.get("events") or [] if isinstance(e, dict)]
        columns, rows = udm.rows(events[:max_rows])
        return QueryResult(columns=columns, rows=rows,
                           truncated=len(events) > max_rows or bool(body.get("moreDataAvailable")), open_url=None)

    async def _udm_search(self, text: str, start: datetime, end: datetime, limit: int) -> dict[str, Any]:
        body = await self.http.get_json(f"{self._api}:udmSearch", operation="udm_search",
                                        params={"query": text, "timeRange.startTime": _rfc3339(start),
                                                "timeRange.endTime": _rfc3339(end), "limit": str(min(limit, 10000))},
                                        headers=await self._auth())
        if not isinstance(body, dict):
            raise ConnectorError("invalid_response", "udm_search: not an object")
        return body

    async def schema(self) -> list[TableSchema]:
        """The UDM event types with events in the last 30 days (the "tables" of a UDM search), with their fields. The last
        day first; then what is left out of the types already found, until nothing is: a type that is rare, such as a mail
        rule, would not be in a sample."""
        end = datetime.now(UTC)
        by_type: dict[str, set[str]] = {}
        days = 1
        for _ in range(SCHEMA_SEARCHES):
            text = " AND ".join(['metadata.event_type != ""', *(f'metadata.event_type != "{k}"' for k in sorted(by_type))])
            body = await self._udm_search(text, end - timedelta(days=days), end, SCHEMA_SAMPLE)
            found = 0
            for e in body.get("events") or []:
                udm_event = (e or {}).get("udm") or {}
                kind = str(((udm_event.get("metadata") or {}).get("eventType")) or "")
                if re.fullmatch(r"[A-Z0-9_]+", kind):
                    found += kind not in by_type
                    by_type.setdefault(kind, set()).update(udm.flatten(udm_event))
            if not found and days == SCHEMA_DAYS:
                break
            days = SCHEMA_DAYS
        return [TableSchema(name=k, columns=[(c, "string") for c in sorted(v)][:500], has_data=True)
                for k, v in sorted(by_type.items())]


PLUGIN = ConnectorType(
    type_id="secops",
    category="siem",
    fields=(
        FieldSpec("region", max_length=40, default="us", pattern=r"[a-z0-9]+(-[a-z0-9]+)*", binds_secrets=True),
        FieldSpec("project_id", max_length=64),
        FieldSpec("customer_id", max_length=64),
        FieldSpec("service_account_json", "secret", max_length=8000),
        FieldSpec("console_url", required=False, max_length=300, pattern=r"https?://[^\s\"'<>]+"),
    ),
    source_severities=cases.PRIORITIES,
    endpoints=("oauth", "api"),
    simulator_key="customer_id",
    simulator_placeholders=lambda: {"service_account_json": auth.placeholder_account(), "region": "eu"},
    default_severity_map={"PRIORITY_CRITICAL": "critical", "PRIORITY_HIGH": "high", "PRIORITY_MEDIUM": "medium",
                          "PRIORITY_LOW": "low", "PRIORITY_INFO": "low"},
    factory=SecOpsConnector,
    capabilities=Capabilities(query_language="udm",
                              query_example='metadata.event_type = "<event type>" AND principal.user.email_addresses = "value"',
                              push_comment=True, push_close=True),
)
