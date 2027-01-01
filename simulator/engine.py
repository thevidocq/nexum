"""Scenario model and deterministic generation.

A scenario starts at `started_at`; its timeline begins `backlog_hours` earlier, so a fresh load already
has history. Each source raises incidents day by day: the incidents of one day depend only on the
scenario seed, the source and the day, so they are the same on every request and after a restart.
What a request sees is the state of each incident at the time of the request (later changes are not
visible yet).
"""

from __future__ import annotations

import hashlib
import ipaddress
import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from simulator.templates import APPS, BAD_DOMAINS, BY_KEY, COUNTRIES, PROCESSES, TEMPLATES, Template

SCENARIO_DIR = Path(__file__).parent / "scenarios"
SOURCE_TYPES = ("sentinel", "splunk", "secops")
FAULT_KINDS = ("rate_limited", "server_error", "unavailable", "auth_failed", "malformed")
DAY = timedelta(days=1)


class ScenarioError(ValueError):
    pass


@dataclass(frozen=True)
class Fault:
    source: str
    kind: str
    every_hours: float = 0.0
    minutes: float = 0.0
    every_incidents: int = 0


@dataclass(frozen=True)
class Source:
    key: str            # unique in the scenario, lower case: also the workspace name
    name: str           # connector name in Nexum
    type: str
    organization: str       # organization code
    incidents_per_day: float
    templates: tuple[Template, ...]


@dataclass(frozen=True)
class Organization:
    code: str
    name: str
    domain: str
    users: tuple[str, ...]
    hosts: tuple[str, ...]
    network: ipaddress.IPv4Network
    # Of a company at work (`activities: written`, simulator/enterprise): how many people, its servers by what they do, ...
    people: int = 0
    servers: dict[str, str] = field(default_factory=dict, hash=False)
    departments: tuple[str, ...] = ()
    attacks: tuple[str, ...] = ()
    city: str = "Pescara"
    office_ip: str = ""
    supplier: str = ""


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    seed: int
    backlog_hours: float
    organizations: dict[str, Organization]
    sources: dict[str, Source]
    faults: tuple[Fault, ...] = ()
    activities: str = "drawn"   # "written": the alarms of activities written from the first step to the last

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name, "description": self.description, "backlog_hours": self.backlog_hours,
            "organizations": [{"code": c.code, "name": c.name} for c in self.organizations.values()],
            "sources": [{"key": s.key, "name": s.name, "type": s.type, "organization": s.organization,
                         "incidents_per_day": s.incidents_per_day} for s in self.sources.values()],
            "faults": [f.__dict__ for f in self.faults],
        }


def available() -> list[str]:
    return sorted(p.stem for p in SCENARIO_DIR.glob("*.yaml"))


def load(name: str) -> Scenario:
    if name not in available():
        raise ScenarioError(f"unknown scenario '{name}'; available: {', '.join(available())}")
    data = yaml.safe_load((SCENARIO_DIR / f"{name}.yaml").read_text(encoding="utf-8"))
    return parse(data)


def parse(data: dict[str, Any]) -> Scenario:
    try:
        organizations: dict[str, Organization] = {}
        sources: dict[str, Source] = {}
        for c in data["organizations"]:
            code = str(c["code"])
            organizations[code] = Organization(code, c["name"], c["domain"], tuple(c.get("users", ())), tuple(c.get("hosts", ())),
                                       ipaddress.IPv4Network(c.get("network", "10.0.0.0/16")), *_company(data, c))
            for s in c["sources"]:
                if s["type"] not in SOURCE_TYPES:
                    raise ScenarioError(f"source type '{s['type']}' is not emulated; emulated: {SOURCE_TYPES}")
                names = s.get("templates", "all")
                templates = TEMPLATES if names == "all" else tuple(BY_KEY[n] for n in names)
                key = s["name"].lower()
                if key in sources:
                    raise ScenarioError(f"duplicate source '{s['name']}'")
                sources[key] = Source(key, s["name"], s["type"], code, float(s["incidents_per_day"]), templates)
        faults = []
        for f in data.get("faults", []):
            if f["kind"] not in FAULT_KINDS:
                raise ScenarioError(f"fault kind '{f['kind']}' unknown; known: {FAULT_KINDS}")
            if f["source"].lower() not in sources:
                raise ScenarioError(f"fault on unknown source '{f['source']}'")
            faults.append(Fault(f["source"].lower(), f["kind"], float(f.get("every_hours", 0)),
                                float(f.get("minutes", 0)), int(f.get("every_incidents", 0))))
        return Scenario(data["name"], data.get("description", ""), int(data.get("seed", 1)),
                        float(data.get("backlog_hours", 24)), organizations, sources, tuple(faults),
                        data.get("activities", "drawn"))
    except (KeyError, TypeError) as exc:
        raise ScenarioError(f"invalid scenario: missing or wrong field {exc}") from exc


def _company(data: dict[str, Any], c: dict[str, Any]) -> tuple[Any, ...]:
    """What only a company at work has; the others have the lists of their users and hosts."""
    if data.get("activities") != "written":
        if not c["users"] or not c["hosts"]:
            raise ScenarioError(f"organization '{c['code']}' has no users or hosts")
        return ()
    return (int(c["people"]), {k: str(v) for k, v in c["servers"].items()}, tuple(c["departments"]), tuple(c["attacks"]),
            c["city"], c["office_ip"], c["supplier"])


@dataclass
class Incident:
    name: str
    number: int
    source: str
    template: Template
    created: datetime
    severity: str
    values: dict[str, str]
    entities: list[dict[str, Any]]
    changes: list[tuple[datetime, dict[str, str]]] = field(default_factory=list)
    malformed: bool = False
    expected: str | None = None  # an evaluation's: what really happened (simulator/evaluation.py)
    rows: Any = None             # an evaluation's: its traces in the logs, in place of the template's
    activity: str | None = None  # what it belongs to, when that is known (simulator/enterprise)
    kind: str = ""
    why: str = ""                # what in the logs decides

    def state_at(self, t: datetime) -> dict[str, Any] | None:
        """The incident as the source shows it at time t, or None if not created yet."""
        if self.created > t:
            return None
        status, severity, classification, modified = "New", self.severity, None, self.created
        for when, change in self.changes:
            if when > t:
                break
            status = change.get("status", status)
            severity = change.get("severity", severity)
            classification = change.get("classification", classification)
            modified = when
        return {"status": status, "severity": severity, "classification": classification, "modified": modified}


def _rng(*parts: object) -> random.Random:
    digest = hashlib.sha256(":".join(map(str, parts)).encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))  # noqa: S311 - reproducible test data, not security


def _weighted(rng: random.Random, weights: dict[str, int]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


class Timeline:
    """Incidents of one running scenario, generated per day and cached."""

    def __init__(self, scenario: Scenario, started_at: datetime):
        self.scenario = scenario
        self.started_at = started_at
        self.origin = started_at - timedelta(hours=scenario.backlog_hours)
        self._days: dict[tuple[str, int], list[Incident]] = {}
        self._numbers: dict[str, int] = {}

    def _day(self, source: Source, day: int) -> list[Incident]:
        key = (source.key, day)
        if key in self._days:
            return self._days[key]
        if day > 0:
            self._day(source, day - 1)  # numbering follows the days in order
        rng = _rng(self.scenario.seed, source.key, day)
        count = max(0, round(rng.gauss(source.incidents_per_day, source.incidents_per_day * 0.25)))
        start = self.origin + day * DAY
        times = sorted(start + timedelta(seconds=rng.uniform(0, 86400)) for _ in range(count))
        organization = self.scenario.organizations[source.organization]
        malformed_every = next((f.every_incidents for f in self.scenario.faults
                                if f.source == source.key and f.kind == "malformed" and f.every_incidents), 0)
        out = []
        for i, created in enumerate(times):
            number = self._numbers.get(source.key, 1000) + 1
            self._numbers[source.key] = number
            template = rng.choices(source.templates, weights=[t.weight for t in source.templates])[0]
            values = _values(rng, organization)
            inc = Incident(
                name=str(uuid.uuid5(uuid.NAMESPACE_URL, f"nexum-sim:{self.scenario.name}:{source.key}:{day}:{i}")),
                number=number, source=source.key, template=template, created=created,
                severity=_weighted(rng, template.severity), values=values,
                entities=_entities(template, values),
                malformed=bool(malformed_every and number % malformed_every == 0))
            for step in template.steps:
                if rng.random() < step.probability:
                    when = created + timedelta(minutes=rng.uniform(*step.after_min))
                    change = {k: v for k, v in (("status", step.status), ("severity", step.severity),
                                                ("classification", step.classification)) if v}
                    inc.changes.append((when, change))
            inc.changes.sort(key=lambda c: c[0])
            out.append(inc)
        self._days[key] = out
        return out

    def incidents(self, source_key: str, now: datetime) -> list[tuple[Incident, dict[str, Any]]]:
        """Incidents of a source created by `now`, with their state at `now`."""
        source = self.scenario.sources[source_key]
        last_day = int((now - self.origin) / DAY)
        out = []
        for day in range(0, max(last_day, 0) + 1):
            for inc in self._day(source, day):
                state = inc.state_at(now)
                if state is not None:
                    out.append((inc, state))
        return out

    def background(self, source_key: str, since: datetime, now: datetime) -> dict[str, list[dict[str, Any]]] | None:
        """What happens in the logs whatever the alarms; none: each alarm brings the usual days of its user."""
        return None

    def find(self, source_key: str, name: str, now: datetime) -> Incident | None:
        for inc, _ in self.incidents(source_key, now):
            if inc.name == name:
                return inc
        return None

    def active_fault(self, source_key: str, now: datetime, kinds: tuple[str, ...]) -> Fault | None:
        for f in self.scenario.faults:
            if f.source != source_key or f.kind not in kinds or not f.every_hours or not f.minutes:
                continue
            period = timedelta(hours=f.every_hours)
            # Windows start one period after the scenario starts, never during the backlog.
            elapsed = now - self.started_at
            if elapsed < period:
                continue
            if elapsed % period < timedelta(minutes=f.minutes):
                return f
        return None


def _values(rng: random.Random, c: Organization) -> dict[str, str]:
    user = rng.choice(c.users)
    country, city = rng.choice(COUNTRIES)
    hosts = list(c.hosts)
    net = c.network
    # An address was drawn here: drawn still, so that the other values of the known scenarios stay as they are.
    rng.randrange(10, max(11, min(net.num_addresses - 2, 60000)))
    host = rng.choice(hosts)
    return {
        "user": user, "upn": f"{user}@{c.domain}", "host": host, "country": country, "city": city,
        "ip": f"{rng.choice((185, 45, 91, 102, 193))}.{rng.randrange(1, 255)}.{rng.randrange(1, 255)}."
              f"{rng.randrange(1, 255)}",
        "ip_internal": str(net.network_address + 11 + hosts.index(host)),  # always the same for a host
        "app": rng.choice(APPS), "domain_bad": rng.choice(BAD_DOMAINS),
        "url": f"https://{rng.choice(BAD_DOMAINS)}/{rng.randrange(10**5, 10**6)}/payload",
        "process": rng.choice(PROCESSES), "hash": hashlib.sha256(str(rng.random()).encode()).hexdigest(),
        "count": str(rng.randrange(40, 900)), "domain": c.domain,
    }


def render(text: str, values: dict[str, str]) -> str:
    return text.format(**values)


def _entities(t: Template, v: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for kind in t.entities:
        if kind == "account":
            out.append({"kind": "Account", "properties": {"accountName": v["user"], "upnSuffix": v["domain"],
                                                           "friendlyName": v["user"]}})
        elif kind == "ip":
            out.append({"kind": "Ip", "properties": {"address": v["ip"], "friendlyName": v["ip"],
                                                      "location": {"countryCode": v["country"], "city": v["city"]}}})
        elif kind == "ip_internal":
            out.append({"kind": "Ip", "properties": {"address": v["ip_internal"], "friendlyName": v["ip_internal"]}})
        elif kind == "host":
            out.append({"kind": "Host", "properties": {"hostName": v["host"], "dnsDomain": "corp.local",
                                                        "friendlyName": v["host"]}})
        elif kind == "file_hash":
            out.append({"kind": "FileHash", "properties": {"hashValue": v["hash"], "algorithm": "SHA256",
                                                            "friendlyName": v["hash"]}})
        elif kind == "url":
            out.append({"kind": "Url", "properties": {"url": v["url"], "friendlyName": v["url"]}})
        elif kind == "process":
            out.append({"kind": "Process", "properties": {"commandLine": v["process"], "friendlyName": v["process"]}})
        elif kind == "domain":
            out.append({"kind": "DnsResolution", "properties": {"domainName": v["domain_bad"],
                                                                 "friendlyName": v["domain_bad"]}})
    return out


def now() -> datetime:
    return datetime.now(UTC)
