"""The connector contract. Plugins live in the top-level `connectors/<name>/` package and implement it.

A plugin module exposes `PLUGIN`, a `ConnectorType`. The core finds plugins through the registry
(`app.connectors.registry`) and never imports a specific one.

Flow of a fetch run (driven by `app.ingestion.runner`):

1. `fetch(since)` yields pages of source records, oldest change first. Each page carries the cursor
   to resume from once that page is stored.
2. For each record that is new or changed, the runner calls `enrich(record)` (e.g. entities need
   a second call on some sources).
3. `normalize(record)` turns it into a `NormalizedAlarm`, or raises `InvalidRecord`: the record goes
   to quarantine and the run continues.

Sources that can be queried (capability `query_language`) also implement `query(...)`: one read-only query on
the organization's source, used by the investigation (`app.investigation.source_query`, which applies the
organization's query limits first), `query_tables(text)`, the tables a query reads (or `InvalidQuery`), and
`relative_time(text)`, the first time in a query that counts from now: the period of a query is its window.
"""

import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.connectors.http import ConnectorError, SourceHttp

FieldKind = Literal["text", "secret", "select", "number", "bool"]


@dataclass(frozen=True)
class FieldSpec:
    """A configuration field. Labels are translated by the UI from `connectors.<type>.<name>`."""

    name: str
    kind: FieldKind = "text"
    required: bool = True
    options: tuple[str, ...] = ()
    default: Any = None
    max_length: int = 300
    pattern: str | None = None  # a text value must match it whole (e.g. a value that becomes part of a host name)
    binds_secrets: bool = False  # the secrets go where this field says: changing it asks for them again


@dataclass(frozen=True)
class Capabilities:
    push_state: bool = False
    push_comment: bool = False  # update_incident() adds a comment to the source incident
    push_labels: bool = False   # update_incident() adds labels (tags) to the source incident
    push_close: bool = False    # update_incident() closes the source incident (on an approval)
    query_language: str | None = None  # e.g. "kql": the source answers read-only queries in this language
    query_example: str = ""  # how a query of this source is written, from its first word: given to the investigation agent


@dataclass
class QueryResult:
    """The answer to one query, as the source returned it, cut to the rows asked for."""

    columns: list[str]
    rows: list[list[Any]]
    truncated: bool          # the source had more rows than `max_rows`
    open_url: str | None     # the same query in the source's own console, when it can be linked


@dataclass
class TableSchema:
    """One table (or index) of a source, as the source describes it."""

    name: str
    columns: list[tuple[str, str]]  # (name, type)
    has_data: bool  # rows received recently: a table that exists but is empty is not worth querying


class InvalidQuery(Exception):
    """The text is not a read-only query this source can run (e.g. a control command)."""


class ForbiddenQuery(InvalidQuery):
    """The text would do more than read this source's own data: write, send data out, run code, read elsewhere."""


MAX_ENTITY_BYTES = 2400


class Entity(BaseModel):
    type: str = Field(max_length=32)     # account, host, ip, url, file_hash, process, mailbox, …
    value: str = Field(max_length=1000)
    details: dict[str, Any] | None = None

    @field_validator("value")
    @classmethod
    def indexable(cls, value: str) -> str:
        """The value is indexed (alarm_entities), and PostgreSQL indexes at most 2704 bytes: fewer than 1000 characters
        when each takes three or four."""
        data = value.encode("utf-8", "replace")
        return value if len(data) <= MAX_ENTITY_BYTES else data[:MAX_ENTITY_BYTES].decode("utf-8", "ignore")


class NormalizedAlarm(BaseModel):
    external_id: str = Field(min_length=1, max_length=200)
    external_ref: str | None = Field(default=None, max_length=100)
    external_url: str | None = Field(default=None, max_length=1000)
    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    source_severity: str = Field(min_length=1, max_length=40)
    source_status: str | None = Field(default=None, max_length=40)
    source_closed: bool = False
    entities_read: bool = True  # False: the source could not give them; those already stored stay
    rule_name: str | None = Field(default=None, max_length=300)
    mitre_tactics: list[str] = Field(default_factory=list)
    mitre_techniques: list[str] = Field(default_factory=list)
    products: list[str] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    first_event_at: datetime | None = None
    last_event_at: datetime | None = None
    source_created_at: datetime | None = None
    source_updated_at: datetime
    raw: dict[str, Any] | None = None


@dataclass
class Page:
    records: list[dict[str, Any]]
    cursor: str | None  # resume point once every record of this page is stored


@dataclass
class SourceRecord:
    """Identity of a raw record before normalisation (to decide whether to enrich it)."""

    external_id: str
    updated_at: datetime | None


class InvalidRecord(Exception):
    """The record cannot be normalised. It is quarantined; the run continues."""


class Connector(ABC):
    def __init__(self, config: dict[str, Any], secrets: dict[str, str], http: SourceHttp,
                 endpoints: dict[str, str] | None = None):
        self.config = config
        self.secrets = secrets
        self.http = http
        # Base URLs replacing the vendor's, by name (`ConnectorType.endpoints`). Only the source simulator
        # sets them (app.connectors.factory); None means the vendor's official endpoints.
        self.endpoints = endpoints

    @abstractmethod
    async def test(self) -> None:
        """Check credentials and minimum permissions. Raises ConnectorError."""

    @abstractmethod
    def fetch(self, since: datetime) -> AsyncIterator[Page]:
        """Records changed at or after `since`, oldest change first, in pages."""

    @abstractmethod
    def identify(self, record: dict[str, Any]) -> SourceRecord:
        """External id and last-change time of a raw record. Raises InvalidRecord."""

    async def enrich(self, record: dict[str, Any]) -> dict[str, Any]:
        """Complete a new or changed record (default: nothing to add)."""
        return record

    @abstractmethod
    def normalize(self, record: dict[str, Any]) -> NormalizedAlarm:
        """Map a raw record to the Nexum alarm. Raises InvalidRecord."""

    def query_tables(self, text: str) -> list[str]:
        """The tables (or indexes) a query reads. Raises InvalidQuery for anything but a read-only query."""
        raise InvalidQuery("This source does not answer queries.")

    def relative_time(self, text: str) -> str | None:
        """The first expression of the query that counts from the moment it runs (KQL's `ago()`), or None. An alarm
        may be days old: such a query reads the last hours instead of the alarm's, and finds nothing."""
        return None

    async def query(self, text: str, start: datetime, end: datetime, max_rows: int) -> QueryResult:
        """Run one read-only query over [start, end]. Raises ConnectorError."""
        raise InvalidQuery("This source does not answer queries.")

    async def schema(self) -> list[TableSchema]:
        """The tables a query can read, with their columns and whether they receive data. Raises ConnectorError."""
        raise ConnectorError("not_supported", "This source does not describe its schema.")

    async def update_incident(self, external_id: str, *, comment: str | None, comment_id: str,
                              labels: list[str], close: str | None = None, outcome: str | None = None) -> None:
        """Write an approved update to the source incident: a comment (created under `comment_id`, so that a
        repeated delivery does not add it twice), labels added to the existing ones and, with `close` (the reason,
        for sources with `push_close`), the incident closed, classified by `outcome` (the approved verdict's; none: a
        duplicate). Raises ConnectorError."""
        raise ConnectorError("not_supported", "This source does not accept updates.")


@dataclass(frozen=True)
class ConnectorType:
    type_id: str
    category: Literal["siem", "edr"]
    fields: tuple[FieldSpec, ...]
    source_severities: tuple[str, ...]
    default_severity_map: dict[str, str]
    factory: type[Connector]
    capabilities: Capabilities = field(default_factory=Capabilities)
    # Names of the base URLs the plugin calls (e.g. "login", "management"). The source simulator serves
    # each of them under /<type_id>/<name>; a plugin without names cannot run against the simulator.
    endpoints: tuple[str, ...] = ()
    # The setting that names the scenario source in the simulator (Sentinel: the workspace name; Splunk: the
    # token). A simulated connector gets placeholders for the other settings.
    simulator_key: str | None = None
    # Values for a simulated connector's settings that a plain placeholder cannot fill (e.g. a key file the plugin
    # must be able to read); called when the simulated connector is created.
    simulator_placeholders: Callable[[], dict[str, Any]] | None = None

    def secret_fields(self) -> set[str]:
        return {f.name for f in self.fields if f.kind == "secret"}


def plain_text(comment: str) -> str:
    """A comment for a source that shows Markdown as it is written: without the signs of bold and code. Paragraphs and
    lists read well as they are."""
    return re.sub(r"`([^`\n]+)`", r"\1", re.sub(r"\*\*(.+?)\*\*", r"\1", comment))
