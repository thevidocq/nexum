"""When a rule of an organization applies: conditions on an alarm (all of them must hold), evaluated in memory, with no
database and no model. Accounts and hosts compare as everywhere in Nexum (app/cases/keys.py): `OSL-DC01` is
`osl-dc01.corp.local`; two names in full with different domains are two hosts."""

import ipaddress
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases.keys import full_key, short_key
from app.core.errors import Invalid
from app.models import Alarm, AlarmEntity
from app.models.alarms import OUTCOMES
from app.models.connectors import SEVERITIES

ONE_OF, STARTS, CONTAINS = "one_of", "starts_with", "contains"
# The fields a condition may read, with their operators.
FIELDS: dict[str, tuple[str, ...]] = {
    "host": (ONE_OF, STARTS, CONTAINS), "account": (ONE_OF, STARTS, CONTAINS), "ip": (ONE_OF,),
    "detection": (ONE_OF, STARTS, CONTAINS), "severity": (ONE_OF,), "outcome": (ONE_OF,)}
ENTITY_TYPES = {"host": ("host", "device"), "account": ("account", "user", "mailbox"), "ip": ("ip",)}
CHOICES = {"severity": tuple(SEVERITIES), "outcome": tuple(o for o in OUTCOMES if o != "duplicate")}
MAX_CONDITIONS, MAX_VALUES, MAX_LENGTH = 10, 100, 300


@dataclass
class Facts:
    """What the conditions read of an alarm."""
    severity: str
    detection: str
    entities: list[tuple[str, str]] = field(default_factory=list)
    outcome: str | None = None


def _same_name(type_: str, value: str, entity: str) -> bool:
    mine, theirs = full_key(type_, value), full_key(type_, entity)
    if mine == theirs:
        return True
    a, b = short_key(type_, value), short_key(type_, entity)
    return a is not None and a == b and (a == mine or b == theirs)  # one of the two is the short name


def _in_network(value: str, entity: str) -> bool:
    try:
        address, network = ipaddress.ip_address(entity.strip()), ipaddress.ip_network(value, strict=False)
    except ValueError:
        return False
    return address.version == network.version and address in network


def _text(op: str, value: str, text: str) -> bool:
    v, t = value.lower(), text.strip().lower()
    return t == v if op == ONE_OF else t.startswith(v) if op == STARTS else v in t


def _holds(condition: dict[str, Any], facts: Facts) -> bool:
    name, op, values = condition["field"], condition["op"], condition["values"]
    if name == "severity":
        return facts.severity in values
    if name == "outcome":
        return facts.outcome in values
    if name == "detection":
        return any(_text(op, v, facts.detection) for v in values)
    found = [(t, v) for t, v in facts.entities if t in ENTITY_TYPES[name]]
    if name == "ip":
        return any(_in_network(v, e) for v in values for _, e in found)
    if op == ONE_OF:
        return any(_same_name(t, v, e) for v in values for t, e in found)
    # As written, and without the domain in front of an account (`CORP\\adm-rossi` starts with `adm-`).
    return any(_text(op, v, e) or _text(op, v, full_key(t, e)) for v in values for t, e in found)


def matches(conditions: list[dict[str, Any]], facts: Facts) -> bool:
    return bool(conditions) and all(_holds(c, facts) for c in conditions)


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
                    raise wrong(name, f"'{v}' is not an IP address or a network.") from exc
        out.append({"field": name, "op": op, "values": values})
    return out


async def facts_of(db: AsyncSession, alarms: list[Alarm], outcomes: dict[uuid.UUID, str | None] | None = None
                   ) -> dict[uuid.UUID, Facts]:
    """The facts of stored alarms. `outcomes`: by alarm, for the conditions on the verdict."""
    out = {a.id: Facts(a.severity, a.rule_name or a.title, outcome=(outcomes or {}).get(a.id)) for a in alarms}
    if out:
        types = [t for group in ENTITY_TYPES.values() for t in group]
        for alarm_id, type_, value in (await db.execute(
                select(AlarmEntity.alarm_id, AlarmEntity.type, AlarmEntity.value)
                .where(AlarmEntity.alarm_id.in_(list(out)), AlarmEntity.type.in_(types)))).all():
            out[alarm_id].entities.append((type_, value))
    return out
