"""How two alarms share an entity: the matching keys of an entity value, the same in Python and in
SQL (the stored columns `alarm_entities.key_full` and `key_short`, migration 0043).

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

from sqlalchemy import and_, func, or_, select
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


def public_addresses(entities: Iterable[tuple[str, str]]) -> set[str]:
    """The public IP addresses among the entities, to tell two origins apart: an IPv6 one by its /64 network, since a
    computer changes the rest of it by itself."""
    out = set()
    for type_, value in entities:
        if type_ == "ip" and joinable(type_, value):
            address = ipaddress.ip_address(value.strip())
            out.add(str(address if address.version == 4 else ipaddress.ip_network((address, 64), strict=False)))
    return out


def other_origin(one: set[str], other: set[str]) -> bool:
    """Both come from the internet, from addresses that have none in common."""
    return bool(one and other and not one & other)


async def addresses_of(db: AsyncSession, alarm_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, set[str]]:
    """The public addresses of each alarm that has some."""
    found: dict[uuid.UUID, list[tuple[str, str]]] = {}
    for alarm_id, value in (await db.execute(select(AlarmEntity.alarm_id, AlarmEntity.value).where(
            AlarmEntity.alarm_id.in_(list(alarm_ids)), AlarmEntity.type == "ip"))).all():
        found.setdefault(alarm_id, []).append(("ip", value))
    return {k: v for k, x in found.items() if (v := public_addresses(x))}


def _forms(type_: str, value: str) -> set[tuple[str, str, str]]:
    """The keys of a value, also of one that joins no alarms (a private address, a short name)."""
    if type_ == "ip" and (public := public_addresses([(type_, value)])):
        return {("full", "ip", x) for x in public}
    return keys(type_, value) or {("full", KIND.get(type_, "other"), full_key(type_, value))}


def same_entities(one: Iterable[tuple[str, str]], other: Iterable[tuple[str, str]]) -> bool:
    """Two alarms about the same entities: each of one is in the other, however it is written, and there is at least one."""
    a, b = [_forms(*x) for x in one], [_forms(*x) for x in other]
    return bool(a and b) and all(any(x & y for y in b) for x in a) and all(any(x & y for y in a) for x in b)


def written_as(value: str):
    """The entities that are this value, whatever its type and however it is written: an account or a host by its short
    name or in full, as in `keys` (`p.bianchi` and `p.bianchi@acme.it`; `WS-12` and `ws-12.corp.local`). For a value
    without a type, such as one a model asks about."""
    v = (value or "").strip().lower()
    match = [AlarmEntity.key_full.in_({v, full_key("account", v)})]
    if account := short_key("account", v):
        match.append(and_(AlarmEntity.type.in_(IDENTITY), AlarmEntity.key_short == account))
    host = None if "@" in v or "\\" in v else short_key("host", v)
    if host:
        match.append(and_(AlarmEntity.type.in_(MACHINE), AlarmEntity.key_short == host))
    return or_(*match)


def having(mine: set[tuple[str, str, str]]):
    """The entities with one of these keys (not empty), in SQL."""
    fulls = sorted({k for t, _, k in mine if t == "full"})
    shorts = {kind: sorted({k for t, kd, k in mine if t == "short" and kd == kind}) for kind in ("identity", "machine")}
    match = [AlarmEntity.key_full.in_(fulls)]
    if shorts["identity"]:
        match.append(and_(AlarmEntity.type.in_(IDENTITY), AlarmEntity.key_short.in_(shorts["identity"])))
    if shorts["machine"]:
        match.append(and_(AlarmEntity.type.in_(MACHINE), AlarmEntity.key_short.in_(shorts["machine"])))
    return or_(*match)


async def sharing(db: AsyncSession, entities: Iterable[tuple[str, str]], *where: Any,
                  types: tuple[str, ...] | None = MATCH_TYPES, hub: int = MAX_FANOUT,
                  hub_between: tuple[datetime, datetime] | None = None) -> dict[uuid.UUID, list[str]]:
    """The other alarms (filtered by `where`) that share a key with these entities, each with the values it shares
    ("type: value", as written in that alarm), hub keys excluded (a key shared by more than `hub` alarms).
    `types`: the entity types that may match (None: every type, as for duplicates). `hub_between`: only alarms with
    their event in this time count for the hub, when `where` looks further: a server with a few alarms a day is not a
    hub because a week adds up. A series counts once: a detection that repeats never makes its own values a hub, nor does
    one that comes from many addresses (a server attacked from the internet)."""
    mine: set[tuple[str, str, str]] = set()
    for type_, value in entities:
        if types is None or type_ in types:
            mine |= keys(type_, value)
    if not mine:
        return {}
    rows = (await db.execute(
        select(Alarm.id, func.coalesce(Alarm.duplicate_of, Alarm.id), AlarmEntity.type, AlarmEntity.value,
               EVENT_AT, func.lower(func.btrim(func.coalesce(func.nullif(Alarm.rule_name, ""), Alarm.title))))
        .join(AlarmEntity, AlarmEntity.alarm_id == Alarm.id)
        .where(*where, *([AlarmEntity.type.in_(types)] if types is not None else []), having(mine))
        .limit(ROW_CAP))).all()
    outside = await addresses_of(db, {r[1] for r in rows}) if len(rows) > hub else {}
    by_key: dict[tuple[str, str, str], set[uuid.UUID | str]] = {}
    hits: list[tuple[uuid.UUID, str, str, set[tuple[str, str, str]]]] = []
    for alarm_id, series, type_, value, at, detection in rows:
        common = keys(type_, value) & mine
        if not common:
            continue
        hits.append((alarm_id, type_, value, common))
        if hub_between and not hub_between[0] <= at <= hub_between[1]:
            continue
        for k in common:
            by_key.setdefault(k, set()).add(detection if series in outside else series)
    hubs = {k for k, ids in by_key.items() if len(ids) > hub}
    out: dict[uuid.UUID, list[str]] = {}
    for alarm_id, type_, value, common in hits:
        if common - hubs:
            label = f"{type_}: {value.strip()[:200]}"
            labels = out.setdefault(alarm_id, [])
            if label not in labels:
                labels.append(label)
    return out


__all__ = ["joinable", "keys", "full_key", "short_key", "having", "sharing", "written_as", "public_addresses",
           "other_origin", "addresses_of", "same_entities", "MAX_FANOUT", "MATCH_TYPES"]
