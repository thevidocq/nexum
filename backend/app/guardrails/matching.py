"""When a rule of an organization applies: conditions on an alarm (all of them must hold), evaluated in memory, with no
database and no model. Accounts and hosts compare as everywhere in Nexum (app/cases/keys.py): `OSL-DC01` is
`osl-dc01.corp.local`; two names in full with different domains are two hosts."""

import ipaddress
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases.keys import IDENTITY, MACHINE, full_key
from app.core.errors import Invalid
from app.domain.alarm_states import OUTCOMES
from app.domain.severity import SEVERITIES
from app.models import Alarm, AlarmEntity

ONE_OF, STARTS, CONTAINS = "one_of", "starts_with", "contains"
# The fields a condition may read, with their operators.
FIELDS: dict[str, tuple[str, ...]] = {
    "host": (ONE_OF, STARTS, CONTAINS), "account": (ONE_OF, STARTS, CONTAINS), "ip": (ONE_OF,),
    "detection": (ONE_OF, STARTS, CONTAINS), "severity": (ONE_OF,), "outcome": (ONE_OF,)}
ENTITY_TYPES = {"host": ("host", "device"), "account": ("account", "user", "mailbox"), "ip": ("ip",)}
CHOICES = {"severity": tuple(SEVERITIES), "outcome": tuple(o for o in OUTCOMES if o != "duplicate")}
MAX_CONDITIONS, MAX_VALUES, MAX_LENGTH = 10, 100, 300


Address = ipaddress.IPv4Address | ipaddress.IPv6Address


@dataclass
class Facts:
    """What the conditions read of an alarm."""
    severity: str  # the source's, before any rule raised it: a rule never stops applying because of itself
    detection: str
    entities: list[tuple[str, str]] = field(default_factory=list)
    outcome: str | None = None
    _addresses: list[Address] | None = None

    def addresses(self) -> list[Address]:
        if self._addresses is None:
            self._addresses = [a for a in (_address(v) for t, v in self.entities if t == "ip") if a is not None]
        return self._addresses


def _address(value: str) -> Address | None:
    try:
        found = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    return getattr(found, "ipv4_mapped", None) or found  # ::ffff:10.0.0.5 is 10.0.0.5


def _short(type_: str, full: str) -> str:
    """The name before `@` of an account, before the first dot of a host; the name itself for anything else."""
    if type_ in IDENTITY:
        return full.split("@", 1)[0]
    return full.split(".", 1)[0] if type_ in MACHINE and _address(full) is None else full


def _text(op: str, values: list[str], text: str) -> bool:
    if op == ONE_OF:
        return text in values
    return any(text.startswith(v) if op == STARTS else v in text for v in values)


def _names(kind: str, values: list[str]) -> Callable[[Facts], bool]:
    fulls = {full_key(kind, v) for v in values}
    shorts = {_short(kind, f) for f in fulls}
    written_short = {f for f in fulls if _short(kind, f) == f}

    def same(type_: str, value: str) -> bool:
        full = full_key(type_, value)
        short = _short(type_, full)
        # The same name, or the same short name when one of the two is written short.
        return full in fulls or short in written_short or (short == full and type_ in (*IDENTITY, *MACHINE) and full in shorts)

    return lambda facts: any(same(t, v) for t, v in facts.entities if t in ENTITY_TYPES[kind])


def _network(value: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    network = ipaddress.ip_network(value, strict=False)
    mapped = getattr(network.network_address, "ipv4_mapped", None)
    return ipaddress.ip_network((mapped, network.prefixlen - 96)) if mapped and network.prefixlen >= 96 else network


def _networks(values: list[str]) -> Callable[[Facts], bool]:
    networks = [_network(v) for v in values]
    single = {n.network_address for n in networks if n.num_addresses == 1}
    wide = [n for n in networks if n.num_addresses > 1]
    return lambda facts: any(a in single or any(a.version == n.version and a in n for n in wide) for a in facts.addresses())


def _condition(condition: dict[str, Any]) -> Callable[[Facts], bool]:
    name, op, values = condition["field"], condition["op"], condition["values"]
    if name == "severity":
        return lambda facts: facts.severity in values
    if name == "outcome":
        return lambda facts: facts.outcome in values
    if name == "ip":
        return _networks(values)
    if name != "detection" and op == ONE_OF:
        return _names(name, values)
    lowered = [v.lower() for v in values]
    if name == "detection":
        return lambda facts: _text(op, lowered, facts.detection.strip().lower())
    # As written, and without the domain in front of an account (`CORP\\adm-rossi` starts with `adm-`).
    return lambda facts: any(_text(op, lowered, v.strip().lower()) or _text(op, lowered, full_key(t, v))
                             for t, v in facts.entities if t in ENTITY_TYPES[name])


class Matcher:
    """The conditions of a rule, prepared once to be read on many alarms. All must hold."""

    def __init__(self, conditions: list[dict[str, Any]]):
        # The cheap ones first.
        self._holds = [_condition(c) for c in sorted(conditions, key=lambda c: c["field"] not in ("severity", "outcome"))]

    def __call__(self, facts: Facts) -> bool:
        return bool(self._holds) and all(holds(facts) for holds in self._holds)


def clean(conditions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The conditions as stored; a wrong one is refused with its field."""
    def wrong(name: str, message: str) -> Invalid:
        return Invalid("guardrail_rule_condition", message, field=name)

    if not 1 <= len(conditions) <= MAX_CONDITIONS:
        raise wrong("conditions", f"From 1 to {MAX_CONDITIONS} conditions.")
    out = []
    for c in conditions:
        name, op = str(c.get("field")), str(c.get("op"))
        if name not in FIELDS or op not in FIELDS[name]:
            raise wrong(name[:40], "This condition does not exist.")
        values = list(dict.fromkeys(v for v in (str(x).strip() for x in c.get("values") or []) if v))
        if not 1 <= len(values) <= MAX_VALUES or any(len(v) > MAX_LENGTH for v in values):
            raise wrong(name, f"From 1 to {MAX_VALUES} values of at most {MAX_LENGTH} characters.")
        if name in CHOICES and not set(values) <= set(CHOICES[name]):
            raise wrong(name, "Value not valid.")
        if name == "ip":
            for v in values:
                try:
                    ipaddress.ip_network(v, strict=False)
                except ValueError as exc:
                    raise Invalid("guardrail_rule_ip", f"'{v}' is not an IP address or a network.", value=v) from exc
        out.append({"field": name, "op": op, "values": values})
    return out


async def facts_of(db: AsyncSession, alarms: list[Alarm], outcomes: dict[uuid.UUID, str | None] | None = None
                   ) -> dict[uuid.UUID, Facts]:
    """The facts of stored alarms. `outcomes`: by alarm, for the conditions on the verdict."""
    out = {a.id: Facts(a.base_severity or a.severity, a.rule_name or a.title, outcome=(outcomes or {}).get(a.id)) for a in alarms}
    if out:
        types = [t for group in ENTITY_TYPES.values() for t in group]
        for alarm_id, type_, value in (await db.execute(
                select(AlarmEntity.alarm_id, AlarmEntity.type, AlarmEntity.value)
                .where(AlarmEntity.alarm_id.in_(list(out)), AlarmEntity.type.in_(types)))).all():
            out[alarm_id].entities.append((type_, value))
    return out
