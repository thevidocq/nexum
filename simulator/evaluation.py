"""The evaluation: alarms whose truth is known, to measure the verdicts of the investigations (docs/SIMULATOR.md).

Ten with plain evidence (`evaluation_cases.py`) and six harder (`evaluation_hard.py`), half attacks and half legitimate.
Each has its own account and host; some of the harder ones have another alarm on them, imported and not judged. They
belong to a source of their own, beside the running scenario: its key holds the moment it refers to, so it needs no state
and never changes the scenario. The cases (`evaluation_groups.py`), alarms that belong together or only look so, are
another source, of another organization."""

import ipaddress
import re
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

from simulator import engine, evaluation_groups
from simulator.evaluation_cases import DOMAIN, OFFICE_IP, PLAIN, Case
from simulator.evaluation_hard import HARD

KEY = re.compile(r"^(oma|cor)-sentinel-(\d{12})$")  # nothing in it says that this is a test: the model may read it
ORGANIZATION, NETWORK = "Officine Adriatiche", ipaddress.IPv4Network("10.60.0.0/16")
CASES: tuple[Case, ...] = (*PLAIN, *HARD)
GROUPS_ORGANIZATION, GROUPS_NETWORK = "Cantieri Ortona", ipaddress.IPv4Network("10.70.0.0/16")


def key_for(now: datetime, groups: bool = False) -> str:
    return f"{'cor' if groups else 'oma'}-sentinel-{now.astimezone(UTC):%Y%m%d%H%M}"


def _incident(case: Case, source: str, created: datetime, number: int, address: int, groups: bool = False) -> engine.Incident:
    domain, network, office = ((evaluation_groups.DOMAIN, GROUPS_NETWORK, evaluation_groups.OFFICE_IP) if groups
                               else (DOMAIN, NETWORK, OFFICE_IP))
    values = {
        "user": case.user, "upn": f"{case.user}@{domain}", "host": case.host, "country": "IT", "city": "Pescara",
        "ip": office, "ip_internal": str(network.network_address + 256 * 3 + 20 + address), "app": "Microsoft Teams",
        "domain_bad": "secure-docs-login.com", "url": "", "process": "", "count": "0", "domain": domain,
        "hash": uuid.uuid5(uuid.NAMESPACE_URL, case.key).hex * 2, **case.values}
    return engine.Incident(name=str(uuid.uuid5(uuid.NAMESPACE_URL, f"nexum-sim:{source}:{number}")), number=number, source=source,
                           template=case.template, created=created, severity=case.severity, values=values,
                           entities=engine._entities(case.template, values), expected=case.expected, rows=case.rows)


def _all(source: str, at: datetime) -> tuple[list[engine.Incident], list[engine.Incident]]:
    """The incidents to judge, in the order of the cases, and those that only happened before them."""
    judged, earlier = [], []
    for n, case in enumerate(CASES):
        # An hour and a half ago the latest, 53 minutes from one another, in an order that does not alternate the answers.
        created = at - timedelta(minutes=90 + 53 * ((n * 7) % len(CASES)))
        judged.append(_incident(case, source, created, 2101 + n, n))
        if case.before:
            other, minutes = case.before
            earlier.append(_incident(other, source, created - timedelta(minutes=minutes), 2151 + n,
                                     n if other.host == case.host else 100 + n))
    return judged, earlier


def _of_groups(source: str, at: datetime) -> list[engine.Incident]:
    """The alarms of the cases, each case after the other; a host has one address."""
    out: list[engine.Incident] = []
    hosts: dict[str, int] = {}
    for hours, group in zip(evaluation_groups.START_HOURS, evaluation_groups.GROUPS, strict=True):
        for case, minutes in group.alarms:
            created = at - timedelta(hours=hours) + timedelta(minutes=minutes)
            out.append(_incident(case, source, created, 2201 + len(out), 40 + hosts.setdefault(case.host, len(hosts)), groups=True))
    return out


class Timeline(engine.Timeline):
    """The incidents, always the same for a key: all open, without faults."""

    def __init__(self, key: str, at: datetime, groups: bool = False):
        code = "COR" if groups else "OMA"
        source = engine.Source(key, f"{code}-SENTINEL", "sentinel", code, 0, ())
        super().__init__(engine.Scenario("evaluation", "", 20261225, 0, {}, {key: source}), at)
        self.groups = groups
        self.judged, earlier = (_of_groups(key, at), []) if groups else _all(key, at)
        self._incidents = sorted([*self.judged, *earlier], key=lambda i: i.created)

    def _day(self, source: engine.Source, day: int) -> list[engine.Incident]:
        return self._incidents if day == 0 else []


@lru_cache(maxsize=8)
def timeline(key: str) -> Timeline | None:
    """None when the key is not an evaluation's."""
    m = KEY.match(key)
    try:
        return Timeline(key, datetime.strptime(m[2], "%Y%m%d%H%M").replace(tzinfo=UTC), m[1] == "cor") if m else None
    except ValueError:
        return None


def answers(key: str) -> list[dict[str, Any]] | None:
    tl = timeline(key)
    if tl is not None and tl.groups:
        names = iter(tl.judged)
        return [{"incident": next(names).name, "case": g.key, "expected": c.expected, "why": g.why, "hard": False,
                 "apart": c.key in g.apart}
                for g in evaluation_groups.GROUPS for c, _ in g.alarms]
    return None if tl is None else [
        {"incident": inc.name, "case": c.key, "expected": c.expected, "why": c.why, "hard": c.hard}
        for inc, c in zip(tl.judged, CASES, strict=True)]
