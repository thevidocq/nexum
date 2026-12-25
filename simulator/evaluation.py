"""The evaluation: alarms whose truth is known, to measure the verdicts of the investigations (docs/SIMULATOR.md).

Ten with plain evidence (`evaluation_cases.py`) and six harder (`evaluation_hard.py`), half attacks and half legitimate.
Each has its own account and host; some of the harder ones have another alarm on them, imported and not judged. They
belong to a source of their own, beside the running scenario: its key holds the moment it refers to, so it needs no state
and never changes the scenario."""

import ipaddress
import re
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

from simulator import engine
from simulator.evaluation_cases import DOMAIN, OFFICE_IP, PLAIN, Case
from simulator.evaluation_hard import HARD

KEY = re.compile(r"^oma-sentinel-(\d{12})$")  # nothing in it says that this is a test: the model may read it
ORGANIZATION, NETWORK = "Officine Adriatiche", ipaddress.IPv4Network("10.60.0.0/16")
CASES: tuple[Case, ...] = (*PLAIN, *HARD)


def key_for(now: datetime) -> str:
    return f"oma-sentinel-{now.astimezone(UTC):%Y%m%d%H%M}"


def _incident(case: Case, source: str, created: datetime, number: int, address: int) -> engine.Incident:
    values = {
        "user": case.user, "upn": f"{case.user}@{DOMAIN}", "host": case.host, "country": "IT", "city": "Pescara",
        "ip": OFFICE_IP, "ip_internal": str(NETWORK.network_address + 256 * 3 + 20 + address), "app": "Microsoft Teams",
        "domain_bad": "secure-docs-login.com", "url": "", "process": "", "count": "0", "domain": DOMAIN,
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


class Timeline(engine.Timeline):
    """The incidents, always the same for a key: all open, without faults."""

    def __init__(self, key: str, at: datetime):
        source = engine.Source(key, "OMA-SENTINEL", "sentinel", "OMA", 0, ())
        super().__init__(engine.Scenario("evaluation", "", 20261225, 0, {}, {key: source}), at)
        self.judged, earlier = _all(key, at)
        self._incidents = sorted([*self.judged, *earlier], key=lambda i: i.created)

    def _day(self, source: engine.Source, day: int) -> list[engine.Incident]:
        return self._incidents if day == 0 else []


@lru_cache(maxsize=8)
def timeline(key: str) -> Timeline | None:
    """None when the key is not an evaluation's."""
    m = KEY.match(key)
    try:
        return Timeline(key, datetime.strptime(m[1], "%Y%m%d%H%M").replace(tzinfo=UTC)) if m else None
    except ValueError:
        return None


def answers(key: str) -> list[dict[str, Any]] | None:
    tl = timeline(key)
    return None if tl is None else [
        {"incident": inc.name, "case": c.key, "expected": c.expected, "why": c.why, "hard": c.hard}
        for inc, c in zip(tl.judged, CASES, strict=True)]
