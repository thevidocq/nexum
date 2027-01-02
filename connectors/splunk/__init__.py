"""Splunk Enterprise Security: notable events (findings in ES 8) of one Splunk deployment, through the REST API.

Minimum permissions, for a Splunk user with an authentication token: the ES role `ess_analyst` with the
capability `edit_notable_events` (approved updates), search access to the notable index and to the indexes the
investigation may read (the organization's query limits narrow them further).

API (management port, usually 8089; Splunk Cloud: https://<stack>.splunkcloud.com:8089):
- test:      GET  /services/authentication/current-context?output_mode=json
- notables:  POST /services/search/jobs  exec_mode=oneshot, output_mode=json: the `notable` macro, which joins each
             notable with its current review (status, owner, urgency, last review time), changed since the cursor,
             oldest change first, paged with `offset`
- updates:   POST /services/notable_update  ruleUIDs=<event_id>, comment, status (5: Closed, with the approval of the verdict).
             The review history (`incident_review_lookup`) is read first, so a repeated delivery adds no second
             comment: each comment ends with its Nexum reference.
- queries:   POST /services/search/jobs  oneshot, the organization's SPL over [start, end]
- schema:    GET  /services/data/indexes; `| tstats` for the indexes with data in the last 30 days; `fieldsummary`
             on a sample of each for its fields
"""

import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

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
from connectors.splunk import notables, spl

PAGE_SIZE = 100
HISTORY_DAYS = 30  # notables older than this are not re-read for a review change
CLOSED_STATUS = "5"
SCHEMA_INDEXES = 40  # indexes sampled for their fields
NOTABLES = ("search `notable` | eval nexum_updated=max(_time, coalesce(review_time, _time))"
            " | where {after} | sort 0 nexum_updated, event_id | head {size}")


def _epoch(dt: datetime) -> str:
    return f"{dt.astimezone(UTC).timestamp():.3f}"


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class SplunkConnector(Connector):
    @property
    def _base(self) -> str:
        if self.endpoints:
            return self.endpoints["api"].rstrip("/")
        base = str(self.config["base_url"]).rstrip("/")
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d{1,5})?", base):
            raise ConnectorError("configuration", "the Splunk REST address must be https://<host>[:port], "
                                 "e.g. https://splunk.example.com:8089")
        return base

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.secrets.get('token', '')}"}

    async def _search(self, text: str, *, operation: str, earliest: datetime | None = None,
                      latest: datetime | None = None, count: int = 0, offset: int = 0) -> dict[str, Any]:
        data = {"search": text, "exec_mode": "oneshot", "output_mode": "json", "count": str(count),
                "offset": str(offset)}
        if earliest:
            data["earliest_time"] = _epoch(earliest)
        if latest:
            data["latest_time"] = _epoch(latest)
        body = await self.http.post_json(f"{self._base}/services/search/jobs", operation=operation, data=data,
                                         headers=self._headers)
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            raise ConnectorError("invalid_response", f"{operation}: no results in the response")
        # A search that stopped half way answers 200, without results: a failure, never "nothing found".
        fatal = [str(m.get("text")) for m in body.get("messages") or [] if isinstance(m, dict) and m.get("type") == "FATAL"]
        if fatal:
            raise ConnectorError("invalid_response", f"{operation}: {' '.join(fatal)[:500]}")
        return body

    async def test(self) -> None:
        await self.http.get_json(f"{self._base}/services/authentication/current-context", operation="current_context",
                                 params={"output_mode": "json"}, headers=self._headers)

    async def fetch(self, since: datetime) -> AsyncIterator[Page]:
        # Pages by key (update time, event id), never by offset: a notable reviewed while the pages are read moves
        # to the end of the order, and an offset would then skip the notable that took its place.
        earliest = min(since, datetime.now(UTC) - timedelta(days=HISTORY_DAYS))
        after = f"nexum_updated>={_epoch(since)}"
        cursor: datetime | None = None
        while True:
            body = await self._search(NOTABLES.format(after=after, size=PAGE_SIZE), operation="list_notables", earliest=earliest,
                                      count=PAGE_SIZE)
            records = [r for r in body["results"] if isinstance(r, dict)]
            for r in records:
                try:
                    t = notables.updated_at(r)
                except InvalidRecord:
                    t = None
                if t and (cursor is None or t > cursor):
                    cursor = t
            yield Page(records=records, cursor=cursor.strftime("%Y-%m-%dT%H:%M:%S.%fZ") if cursor else None)
            if len(records) < PAGE_SIZE:
                return
            last = records[-1]
            try:
                key = float(last["nexum_updated"])
            except (KeyError, TypeError, ValueError):
                raise ConnectorError("invalid_response", "list_notables: a notable without its update time") from None
            after = (f"nexum_updated>{key:.6f} OR (nexum_updated={key:.6f} AND "
                     f"event_id>{_quote(str(last.get('event_id') or ''))})")

    def identify(self, record: dict[str, Any]) -> SourceRecord:
        event_id = record.get("event_id")
        if not isinstance(event_id, str) or not event_id:
            raise InvalidRecord("notable without 'event_id'")
        return SourceRecord(external_id=event_id, updated_at=notables.updated_at(record))

    def normalize(self, record: dict[str, Any]) -> NormalizedAlarm:
        return notables.normalize(record, self.config.get("web_url"))

    async def update_incident(self, external_id: str, *, comment: str | None, comment_id: str,
                              labels: list[str], close: str | None = None, outcome: str | None = None) -> None:
        """A comment (ending with its Nexum reference, so a repeated delivery is recognized) and, with `close`, the
        status Closed. Splunk ES notables have no labels."""
        marker = f"[nexum:{comment_id}]"
        text = "\n\n".join(x for x in (comment and plain_text(comment), close) if x)
        if text and await self._has_comment(external_id, marker):
            text = ""
        data: dict[str, str] = {"ruleUIDs": external_id}
        if text:
            data["comment"] = f"{text[:9000]}\n\n{marker}"
        if close:
            data["status"] = CLOSED_STATUS
        if len(data) == 1:
            return
        body = await self.http.post_json(f"{self._base}/services/notable_update", operation="notable_update", once=True,
                                         data={**data, "output_mode": "json"}, headers=self._headers)
        if isinstance(body, dict) and body.get("success") is False:
            raise ConnectorError("invalid_response", f"notable_update: {str(body.get('message'))[:300]}")

    async def _has_comment(self, event_id: str, marker: str) -> bool:
        body = await self._search(
            f"| inputlookup incident_review_lookup | search rule_id={_quote(event_id)} "
            f"comment={_quote('*' + marker + '*')} | stats count", operation="review_history", count=1)
        rows = body["results"]
        return bool(rows) and str(rows[0].get("count", "0")) not in ("0", "")

    def query_tables(self, text: str) -> list[str]:
        return spl.indexes(text)

    def relative_time(self, text: str) -> str | None:
        return spl.relative_time(text)

    async def query(self, text: str, start: datetime, end: datetime, max_rows: int) -> QueryResult:
        body = await self._search(spl.search_text(text), operation="query", earliest=start, latest=end,
                                  count=max_rows + 1)
        rows = [r for r in body["results"] if isinstance(r, dict)]
        fields = [f.get("name") if isinstance(f, dict) else f for f in body.get("fields") or []]
        columns = [str(c) for c in fields if c] or list(dict.fromkeys(k for r in rows for k in r))
        columns = [c for c in columns if not c.startswith("_") or c in ("_time", "_raw")]
        return QueryResult(columns=columns, rows=[[r.get(c) for c in columns] for r in rows[:max_rows]],
                           truncated=len(rows) > max_rows, open_url=self._search_link(text, start, end))

    def _search_link(self, text: str, start: datetime, end: datetime) -> str | None:
        web = self.config.get("web_url")
        if not web or self.endpoints:
            return None
        from urllib.parse import urlencode
        return (f"{web.rstrip('/')}/en-US/app/search/search?"
                + urlencode({"q": spl.search_text(text), "earliest": _epoch(start), "latest": _epoch(end)}))

    async def schema(self) -> list[TableSchema]:
        """The deployment's event indexes, which received data in the last 30 days, and their fields (from the
        latest 500 events of each: an index without events in the last day has its fields too)."""
        body = await self.http.get_json(f"{self._base}/services/data/indexes", operation="indexes",
                                        params={"output_mode": "json", "count": "0", "datatype": "event"},
                                        headers=self._headers)
        entries = body.get("entry") if isinstance(body, dict) else None
        if not isinstance(entries, list):
            raise ConnectorError("invalid_response", "indexes: no entry in the response")
        names = sorted({str(e["name"]) for e in entries if isinstance(e, dict) and e.get("name")
                        and not str(e["name"]).startswith("_")})
        end = datetime.now(UTC)
        counts = await self._search("| tstats count where index=* by index", operation="index_usage",
                                    earliest=end - timedelta(days=30), latest=end)
        with_data = {str(r.get("index")) for r in counts["results"] if isinstance(r, dict)}
        out = []
        for name in names:
            cols: list[tuple[str, str]] = []
            if name in with_data and len(out) < SCHEMA_INDEXES:
                fields = await self._search(f"search index={_quote(name)} | head 500 | fieldsummary | fields field",
                                            operation="fields", earliest=end - timedelta(days=30), latest=end)
                cols = [(str(r["field"]), "string") for r in fields["results"]
                        if isinstance(r, dict) and r.get("field") and re.fullmatch(r"[\w.:-]+", str(r["field"]))]
            out.append(TableSchema(name=name, columns=cols[:500], has_data=name in with_data))
        return out


PLUGIN = ConnectorType(
    type_id="splunk",
    category="siem",
    fields=(
        FieldSpec("base_url", max_length=300, binds_secrets=True),
        FieldSpec("token", "secret", max_length=2000),
        FieldSpec("web_url", required=False, max_length=300, pattern=r"https?://[^\s\"'<>]+"),
    ),
    source_severities=notables.URGENCIES,
    endpoints=("api",),
    simulator_key="token",
    default_severity_map={"critical": "critical", "high": "high", "medium": "medium", "low": "low",
                          "informational": "low"},
    factory=SplunkConnector,
    capabilities=Capabilities(query_language="spl", query_example='index=<index> <field>="value" | table _time <field>',
                              push_comment=True, push_close=True),
)
