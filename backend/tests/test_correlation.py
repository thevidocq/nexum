"""The correlation engine: which alarms share an entity (all forms of an account or a host, hub values excluded,
never another organization), which candidates the investigation gets, and how its chain becomes a case."""

import datetime as dt

from app.cases import chains, duplicates
from app.cases.keys import MAX_FANOUT, keys, other_origin, public_addresses
from app.core.db import session_scope
from app.models import Alarm, Connector
from tests.conftest import make_alarm, make_connector, make_organization, owner_conn, sign_in
from tests.test_ai import world


def _entity(tid, alarm, typ, value):
    with owner_conn() as c:
        c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)", (tid, alarm, typ, value))


def _set(alarm, **values):
    cols = ", ".join(f"{k} = %s" for k in values)
    with owner_conn() as c:
        c.execute(f"UPDATE alarms SET {cols} WHERE id = %s", (*values.values(), alarm))  # noqa: S608 - fixed keys


def _row(alarm, column):
    with owner_conn() as c:
        return c.execute(f"SELECT {column} FROM alarms WHERE id = %s", (alarm,)).fetchone()[0]  # noqa: S608


async def _candidates(w):
    async with session_scope("tenant", w["tid"]) as db:
        return await chains.candidates(db, await db.get(Alarm, w["alarm"]))


def test_keys_of_account_and_host_forms():
    upn, sam, bare = keys("account", "A.Ferri@bank.it"), keys("account", "BANK\\a.ferri"), keys("account", "a.ferri")
    assert upn & sam and upn & bare and sam & bare
    assert keys("host", "BO-WS-0114.corp.local") & keys("host", "bo-ws-0114")
    assert not keys("host", "BO-WS-0114") & keys("account", "bo-ws-0114")  # a host never meets an account
    assert not keys("mailbox", "a.ferri@evil.com") & keys("account", "BANK\\a.ferri")  # a mailbox by its full address
    assert keys("ip", "10.0.0.1") == set() and keys("account", "ab") == set()


async def test_candidates_meet_every_form_and_stay_in_the_organization(client):
    w = world()  # account a.ferri@bancaorizzonte.it, host BO-WS-0114, IPs 10.10.4.7 and 185.220.101.4
    sam = make_alarm(w["tid"], w["bo"], w["k"], "Kerberos ticket for BANCAORIZZONTE\\a.ferri")
    _entity(w["tid"], sam, "account", "BANCAORIZZONTE\\a.ferri")
    fqdn = make_alarm(w["tid"], w["bo"], w["k"], "Suspicious process on bo-ws-0114.corp.local")
    _entity(w["tid"], fqdn, "host", "bo-ws-0114.corp.local")
    private = make_alarm(w["tid"], w["bo"], w["k"], "Scan from 10.10.4.7")
    _entity(w["tid"], private, "ip", "10.10.4.7")
    closed = make_alarm(w["tid"], w["bo"], w["k"], "Old sign-in of a.ferri")
    _entity(w["tid"], closed, "account", "a.ferri@bancaorizzonte.it")
    _set(closed, state="closed", outcome="false_positive", closed_at=dt.datetime.now(dt.UTC))
    other_org = make_organization(w["tid"], "Altra Banca")
    k2 = make_connector(w["tid"], other_org, "AB-PROD")
    foreign = make_alarm(w["tid"], other_org, k2, "Sign-in of a.ferri elsewhere")
    _entity(w["tid"], foreign, "account", "a.ferri@bancaorizzonte.it")

    found = await _candidates(w)
    assert {c["alarm_id"] for c in found} == {str(sam), str(fqdn)}
    shared = {c["alarm_id"]: c["shared"] for c in found}
    assert shared[str(sam)] == ["account: BANCAORIZZONTE\\a.ferri"] and shared[str(fqdn)] == ["host: bo-ws-0114.corp.local"]


async def test_candidates_keep_those_sharing_more_then_the_closest(client):
    w = world()
    far = []
    for i in range(10):  # hours before, sharing only the host
        a = make_alarm(w["tid"], w["bo"], w["k"], f"Old host alarm {i}", minutes_ago=600 + i)
        _entity(w["tid"], a, "host", "BO-WS-0114")
        far.append(a)
    near = []
    for i in range(10):  # minutes apart, sharing only the public IP
        a = make_alarm(w["tid"], w["bo"], w["k"], f"Recent IP alarm {i}", minutes_ago=3 + i)
        _entity(w["tid"], a, "ip", "185.220.101.4")
        near.append(a)
    both = make_alarm(w["tid"], w["bo"], w["k"], "Host and account", minutes_ago=900)
    _entity(w["tid"], both, "host", "BO-WS-0114.corp.local")
    _entity(w["tid"], both, "account", "a.ferri")
    found = await _candidates(w)
    ids = [c["alarm_id"] for c in found]
    assert len(ids) == chains.MAX_CANDIDATES
    assert str(both) in ids  # two values in common: first, however far in time
    assert {str(a) for a in near} <= set(ids)  # then the closest in time
    times = [c["first_event_at"] for c in found]
    assert times == sorted(times)  # shown in time order


async def test_hub_values_never_join_counted_on_all_alarms(client):
    w = world()
    for i in range(MAX_FANOUT + 1):  # the public IP in more alarms than the fan-out: a gateway
        a = make_alarm(w["tid"], w["bo"], w["k"], f"Gateway {i}", minutes_ago=i)
        _entity(w["tid"], a, "ip", "185.220.101.4")
    assert await _candidates(w) == []


async def test_proposal_never_takes_an_alarm_closed_meanwhile(client):
    w = world()
    step = make_alarm(w["tid"], w["bo"], w["k"], "Inbox rule by a.ferri")
    _entity(w["tid"], step, "account", "a.ferri@bancaorizzonte.it")
    gone = make_alarm(w["tid"], w["bo"], w["k"], "Token theft by a.ferri")
    _entity(w["tid"], gone, "account", "a.ferri@bancaorizzonte.it")
    found = {c["alarm_id"]: c for c in await _candidates(w)}
    assert set(found) == {str(step), str(gone)}
    # Closed by an analyst while the investigation ran.
    _set(gone, state="closed", outcome="false_positive", closed_at=dt.datetime.now(dt.UTC))
    verdict = {"chain": {"role": "Initial access.", "alarms": [{"alarm_id": str(step), "role": "Persistence."},
                                                               {"alarm_id": str(gone), "role": "Collection."}]}}
    async with session_scope("tenant", w["tid"]) as db:
        case = await chains.propose(db, w["alarm"], verdict)
        await db.commit()
    assert case is not None and _row(step, "case_id") == case.id and _row(w["alarm"], "case_id") == case.id
    assert _row(gone, "case_id") is None
    assert _row(step, "case_status") == "to_verify" and case.status == "to_verify"  # a proposal until approved


async def test_duplicates_meet_the_account_in_another_form(client):
    w = world()
    _set(w["alarm"], rule_name="Impossible travel")
    dup = make_alarm(w["tid"], w["bo"], w["k"], "Impossible travel again")
    _set(dup, rule_name="Impossible travel", created_at=dt.datetime.now(dt.UTC))
    _entity(w["tid"], dup, "account", "BANCAORIZZONTE\\A.Ferri")
    async with session_scope("tenant", w["tid"]) as db:
        n = await duplicates.detect(db, await db.get(Connector, w["k"]), [dup])
        await db.commit()
    assert n == 1 and _row(dup, "duplicate_of") == w["alarm"]


async def _detect(w, *ids):
    async with session_scope("tenant", w["tid"]) as db:
        connector = await db.get(Connector, w["k"])
        n = await duplicates.detect(db, connector, list(ids))
        await db.commit()
    return n


async def test_the_same_account_from_another_address_is_no_duplicate(client):
    """The user's VPN, then an attack with the stolen password: closing the first must not close the second."""
    w = world()  # a.ferri@bancaorizzonte.it from 185.220.101.4
    title = _row(w["alarm"], "title")
    elsewhere, again, once_more, unknown = (make_alarm(w["tid"], w["bo"], w["k"], title) for _ in range(4))
    for a, ip in ((elsewhere, "193.40.29.117"), (again, "193.40.29.117"), (once_more, "185.220.101.4"), (unknown, None)):
        _entity(w["tid"], a, "account", "a.ferri")
        if ip:
            _entity(w["tid"], a, "ip", ip)
    assert await _detect(w, elsewhere, again, once_more, unknown) == 3
    assert _row(elsewhere, "duplicate_of") is None and _row(again, "duplicate_of") == elsewhere
    assert _row(once_more, "duplicate_of") == w["alarm"] == _row(unknown, "duplicate_of")  # no address: nothing says otherwise


async def test_an_organization_can_keep_them_as_duplicates(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    url = f"/api/v1/organizations/{w['bo']}/guardrails"
    version = (await client.get(url)).json()["version"]
    r = await client.patch(f"{url}/duplicate_address", json={"version": version, "active": False})
    assert r.status_code == 200, r.text
    other = make_alarm(w["tid"], w["bo"], w["k"], _row(w["alarm"], "title"))
    _entity(w["tid"], other, "account", "a.ferri")
    _entity(w["tid"], other, "ip", "193.40.29.117")
    assert await _detect(w, other) == 1


async def test_a_server_attacked_from_many_addresses_is_no_hub(client):
    w = world()
    for i in range(MAX_FANOUT + 5):
        a = make_alarm(w["tid"], w["bo"], w["k"], "Brute force", minutes_ago=5)
        _entity(w["tid"], a, "host", "BO-WS-0114")
        _entity(w["tid"], a, "ip", f"203.0.114.{i + 1}" if i % 2 else f"91.79.246.{i + 1}")
    assert await _candidates(w)


def test_an_ipv6_address_is_its_network():
    one, other = (public_addresses([("ip", f"2a01:4f8:c17:b0f::{x}")]) for x in ("1", "ab12"))
    assert one == other and not other_origin(one, other) and public_addresses([("ip", "10.0.0.1"), ("ip", "x")]) == set()
