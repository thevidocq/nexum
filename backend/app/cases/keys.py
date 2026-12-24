"""How two alarms share an entity: the matching keys of an entity value, the same in Python and in SQL.

An account comes as a UPN (`a.ferri@bank.it`), as `DOMAIN\\a.ferri` or as a bare name; a host as a short name
(`BO-WS-0114`) or as an FQDN (`bo-ws-0114.corp.local`). Each value has a full key (lower case, an account without
its `DOMAIN\\` prefix) and, for accounts and hosts, a short key (the name before `@`, the name before the first dot).
Two values match when their full keys are equal, or their short keys within the same kind (accounts with accounts,
hosts with hosts). A mailbox matches by its full address only (a sender is often outside the organization); IP
addresses by their value. Keys are compared within one organization only.

A key shared by more than MAX_FANOUT alarms (a gateway, a scanner, a shared mailbox, a common short name such as
`admin`) says nothing about one story and never joins alarms: counted on every matching alarm (a series, the alarm and
those that repeat it, once), never on a sample.
"""

import ipaddress
import re
import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases.timing import EVENT_AT
from app.models import Alarm, AlarmEntity

IDENTITY = ("account", "user")
MACHINE = ("host", "device")
KIND = {"account": "identity", "user": "identity", "mailbox": "identity", "host": "machine", "device": "machine",
        "ip": "ip"}
MATCH_TYPES = tuple(KIND)
MAX_FANOUT = 15
# A guard on the rows read for one alarm; far above any real case (a value past MAX_FANOUT is excluded anyway).
ROW_CAP = 20_000
# An address written as a host (IPv4 digits and dots, or anything with a colon): never cut at the first dot.
_IP_LIKE = re.compile(r"^([0-9.]+|.*:.*)$")


def joinable(type_: str, value: str) -> bool:
    """Values that may join alarms: at least 3 characters; an IP address only when public."""
    value = (value or "").strip()
    if len(value) < 3:
        return False
    if type_ == "ip":
        try:
            return ipaddress.ip_address(value).is_global
        except ValueError:
            return False
    return True


def full_key(type_: str, value: str) -> str:
    v = (value or "").strip().lower()
    return v.rsplit("\\", 1)[-1] if type_ in IDENTITY else v


def short_key(type_: str, value: str) -> str | None:
    """The name before `@` of an account, before the first dot of a host (the value itself when already short)."""
    f = full_key(type_, value)
    if type_ in IDENTITY:
        s = f.split("@", 1)[0]
    elif type_ in MACHINE and not _IP_LIKE.match(f):
        s = f.split(".", 1)[0]
    else:
        return None
    return s if len(s) >= 3 else None


def keys(type_: str, value: str) -> set[tuple[str, str, str]]:
    """The keys of a value: ("full", kind, key) and, for accounts and hosts, ("short", kind, key)."""
    kind = KIND.get(type_, "other")  # any other entity (a hash, a URL, a file): by its value
    if not joinable(type_, value):
        return set()
    out = {("full", kind, full_key(type_, value))}
    s = short_key(type_, value)
    if s:
        out.add(("short", kind, s))
    return out


def _full_sql():
    lowered = func.lower(func.trim(AlarmEntity.value))
    return case((AlarmEntity.type.in_(IDENTITY), func.regexp_replace(lowered, r"^.*\\", "")), else_=lowered)


def _short_sql():
    full = _full_sql()
    return case((AlarmEntity.type.in_(IDENTITY), func.split_part(full, "@", 1)),
                (and_(AlarmEntity.type.in_(MACHINE), ~full.op("~")(_IP_LIKE.pattern)), func.split_part(full, ".", 1)),
                else_=literal(None))


def written_as(value: str):
    """The entities that are this value, whatever its type and however it is written: an account or a host by its short
    name or in full, as in `keys` (`p.bianchi` and `p.bianchi@acme.it`; `WS-12` and `ws-12.corp.local`). For a value
    without a type, such as one a model asks about."""
    v = (value or "").strip().lower()
    match = [_full_sql().in_({v, full_key("account", v)})]
    if account := short_key("account", v):
        match.append(and_(AlarmEntity.type.in_(IDENTITY), _short_sql() == account))
    host = None if "@" in v or "\\" in v else short_key("host", v)
    if host:
        match.append(and_(AlarmEntity.type.in_(MACHINE), _short_sql() == host))
    return or_(*match)


async def sharing(db: AsyncSession, entities: Iterable[tuple[str, str]], *where: Any,
                  types: tuple[str, ...] | None = MATCH_TYPES, hub: int = MAX_FANOUT,
                  hub_between: tuple[datetime, datetime] | None = None) -> dict[uuid.UUID, list[str]]:
    """The other alarms (filtered by `where`) that share a key with these entities, each with the values it shares
    ("type: value", as written in that alarm), hub keys excluded (a key shared by more than `hub` alarms).
    `types`: the entity types that may match (None: every type, as for duplicates). `hub_between`: only alarms with
    their event in this time count for the hub, when `where` looks further: a server with a few alarms a day is not a
    hub because a week adds up. A series counts once: a detection that repeats never makes its own values a hub."""
    mine: set[tuple[str, str, str]] = set()
    for type_, value in entities:
        if types is None or type_ in types:
            mine |= keys(type_, value)
    if not mine:
        return {}
    fulls = sorted({k for t, _, k in mine if t == "full"})
    shorts = {kind: sorted({k for t, kd, k in mine if t == "short" and kd == kind}) for kind in ("identity", "machine")}
    match = [_full_sql().in_(fulls)]
    if shorts["identity"]:
        match.append(and_(AlarmEntity.type.in_(IDENTITY), _short_sql().in_(shorts["identity"])))
    if shorts["machine"]:
        match.append(and_(AlarmEntity.type.in_(MACHINE), _short_sql().in_(shorts["machine"])))
    rows = (await db.execute(
        select(Alarm.id, func.coalesce(Alarm.duplicate_of, Alarm.id), AlarmEntity.type, AlarmEntity.value,
               EVENT_AT).join(AlarmEntity, AlarmEntity.alarm_id == Alarm.id)
        .where(*where, *([AlarmEntity.type.in_(types)] if types is not None else []), or_(*match))
        .limit(ROW_CAP))).all()
    by_key: dict[tuple[str, str, str], set[uuid.UUID]] = {}
    hits: list[tuple[uuid.UUID, str, str, set[tuple[str, str, str]]]] = []
    for alarm_id, series, type_, value, at in rows:
        common = keys(type_, value) & mine
        if not common:
            continue
        hits.append((alarm_id, type_, value, common))
        if hub_between and not hub_between[0] <= at <= hub_between[1]:
            continue
        for k in common:
            by_key.setdefault(k, set()).add(series)
    hubs = {k for k, ids in by_key.items() if len(ids) > hub}
    out: dict[uuid.UUID, list[str]] = {}
    for alarm_id, type_, value, common in hits:
        if common - hubs:
            label = f"{type_}: {value.strip()[:200]}"
            labels = out.setdefault(alarm_id, [])
            if label not in labels:
                labels.append(label)
    return out


__all__ = ["joinable", "keys", "full_key", "short_key", "sharing", "written_as", "MAX_FANOUT", "MATCH_TYPES"]
